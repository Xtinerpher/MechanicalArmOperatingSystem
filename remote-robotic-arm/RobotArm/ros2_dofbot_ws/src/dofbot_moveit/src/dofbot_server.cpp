#include <iostream>
#include <algorithm>
#include <cmath>
#include <limits>
#include <ament_index_cpp/get_package_share_directory.hpp>
#include <rclcpp/rclcpp.hpp>
#include "dofbot_kinemarics.h"
#include "dofbot_info/srv/kinemarics.hpp"
using namespace KDL;
using namespace std;
Dofbot dofbot = Dofbot();
// 弧度转角度
const float RA2DE = 180.0f / M_PI;
// 角度转弧度
const float DE2RA = M_PI / 180.0f;
std::string urdf_file;
int a = 0;
// Task-17 pick (#9): grasp centre 20 mm above the board on the tool axis. Three taught
// grasps of a 29 mm block put it 0.10 m from the wrist (finger root); the taught far
// limit holds the block nearer the finger tips (~0.118 m), so far targets may use up
// to 0.12 m. Shorter lengths are tried first so near targets keep the firmer grasp.
const double kToolLengths[] = {0.10, 0.11, 0.12};
const double kPickHeight = 0.020;
// Accept a configuration only if FK puts the wrist and the grasp centre within this.
const double kMaxResidual = 0.002;

// Wrist target that puts the grasp centre over (tar_x, tar_y) at kPickHeight.
vector<double> pick_wrist_target(double tar_x, double tar_y, double roll, double tool) {
    double angle = atan2(tar_x, tar_y);
    double distance = hypot(tar_x, tar_y) - tool * sin((180 + roll) * DE2RA);
    return {distance * sin(angle), distance * cos(angle),
            kPickHeight + tool * cos((180 + roll) * DE2RA)};
}

double distance3(const vector<double> &a, const vector<double> &b) {
    return sqrt(pow(a[0] - b[0], 2) + pow(a[1] - b[1], 2) + pow(a[2] - b[2], 2));
}

// Joint 5 turns the wrist frame about its own z (the tool axis). Pick the angle that
// leaves the wrist x axis (finger closing direction) with no board-y component, so the
// fingers stay square to the board edges, as a yaw-0 pose would if it were reachable.
bool square_fingers(vector<double> &joints) {
    vector<double> pose, unturned(joints);
    unturned[4] = 0;
    if (!dofbot.dofbot_getFK(urdf_file.c_str(), unturned, pose) || pose.size() < 6) return false;
    double r = pose[3], p = pose[4], y = pose[5];
    double x_y = sin(y) * cos(p);                                  // R[1][0]
    double y_y = sin(y) * sin(p) * sin(r) + cos(y) * cos(r);       // R[1][1]
    double angle = atan2(-x_y, y_y);
    // Two opposite angles square the fingers; keep the one nearer the centred servo.
    joints[4] = angle > M_PI / 2 ? angle - M_PI : angle < -M_PI / 2 ? angle + M_PI : angle;
    return true;
}

// Servo ranges as in the client (KDL does not enforce them), then FK of the wrist and
// of the grasp centre along the tool axis (the wrist z axis; joint 5 turns about it).
bool usable_solution(vector<double> &joints, const vector<double> &wrist, double tool,
                     const vector<double> &centre) {
    if (joints.size() != 5) return false;
    for (int i = 0; i < 5; ++i) {
        double servo = joints[i] * RA2DE + 90;
        if (!std::isfinite(servo) || servo < 0 || servo > (i == 4 ? 270 : 180)) return false;
    }
    vector<double> pose;
    if (!dofbot.dofbot_getFK(urdf_file.c_str(), joints, pose) || pose.size() < 6) return false;
    double r = pose[3], p = pose[4], y = pose[5];
    vector<double> axis{cos(y) * sin(p) * cos(r) + sin(y) * sin(r),
                        sin(y) * sin(p) * cos(r) - cos(y) * sin(r), cos(p) * cos(r)};
    vector<double> reached{pose[0] + tool * axis[0], pose[1] + tool * axis[1], pose[2] + tool * axis[2]};
    return distance3(pose, wrist) <= kMaxResidual && distance3(reached, centre) <= kMaxResidual;
}
bool srvicecallback(const std::shared_ptr<dofbot_info::srv::Kinemarics::Request> request,
                    std::shared_ptr<dofbot_info::srv::Kinemarics::Response> response) {

    response->success = false;
    response->reason = "unsupported operation or no finite solution";
    if (request->kin_name == "fk") {
        double joints[]{request->cur_joint1, request->cur_joint2, request->cur_joint3, request->cur_joint4,
                        request->cur_joint5};
        // 定义目标关节角容器
        vector<double> initjoints;
        // 定义位姿容器
        vector<double> initpos;
        // 目标关节角度单位转换,由角度转换成弧度
        for (int i = 0; i < 5; ++i) {
            initjoints.push_back((joints[i] - 90) * DE2RA);
        }
        // 调取正解函数,获取当前位姿
        if (!dofbot.dofbot_getFK(urdf_file.c_str(), initjoints, initpos) || initpos.size() < 6) {
            response->x = response->y = response->z = std::numeric_limits<double>::quiet_NaN();
            return true;
        }
        cout << "--------- Fk ---------" << a << "--------- Fk ---------" << endl;
        cout << "XYZ坐标 ： " << initpos.at(0) << " ," << initpos.at(1) << " ," << initpos.at(2) << endl;
        cout << "Roll,Pitch,Yaw： " << initpos.at(3) << " ," << initpos.at(4) << " ," << initpos.at(5) << endl;
        response->x = initpos.at(0);
        response->y = initpos.at(1);
        response->z = initpos.at(2);
        response->roll = initpos.at(3);
        response->pitch = initpos.at(4);
        response->yaw = initpos.at(5);
        response->success = std::all_of(initpos.begin(), initpos.end(), [](double v) { return std::isfinite(v); });
        if (response->success) response->reason.clear();
    }
    if (request->kin_name == "ik") {
        const double invalid = std::numeric_limits<double>::quiet_NaN();
        response->joint1 = response->joint2 = response->joint3 = invalid;
        response->joint4 = response->joint5 = invalid;
        if (!std::isfinite(request->tar_x) || !std::isfinite(request->tar_y) ||
            !std::isfinite(request->tar_z)) return true;
        // 抓取的位姿: the course roll first, so reachable targets keep their posture.
        double Roll = 2.5 * request->tar_y * 100 - 207.5;
        vector<double> rolls{Roll};
        // Near the far edge that roll needs servo 2 below 0, and the near corners need
        // steeper attitudes; try others nearest first.
        vector<double> fallback;
        for (double candidate = -160; candidate <= -90; candidate += 5)
            if (candidate != Roll) fallback.push_back(candidate);
        std::stable_sort(fallback.begin(), fallback.end(), [Roll](double lhs, double rhs) {
            return fabs(lhs - Roll) < fabs(rhs - Roll);
        });
        rolls.insert(rolls.end(), fallback.begin(), fallback.end());
        double base = atan2(request->tar_x, request->tar_y);
        vector<double> centre{request->tar_x, request->tar_y, kPickHeight};
        vector<double> outjoints;
        bool solved = false;
        ///////////////  前后跟随  ///////////////
        bool follow = request->tar_z >= 0.2;
        if (follow) {
            vector<double> targetXYZ{request->tar_x, request->tar_y, request->tar_z};
            vector<double> targetRPY{-90 * DE2RA, 0, 0};
            solved = dofbot.dofbot_getIK(urdf_file.c_str(), targetXYZ, targetRPY, outjoints) &&
                     outjoints.size() == 5 &&
                     std::all_of(outjoints.begin(), outjoints.end(),
                                 [](double angle) { return std::isfinite(angle); });
        }
        for (double tool : kToolLengths) {
            if (solved || follow) break;
            for (double roll : rolls) {
                vector<double> targetXYZ = pick_wrist_target(request->tar_x, request->tar_y, roll, tool);
                // Yaw follows the base: with only five joints, a fixed yaw is unreachable once
                // the base turns, and LMA then trades roll for it.
                vector<double> targetRPY{roll * DE2RA, 0, -base};
                outjoints.clear();
                if (!dofbot.dofbot_getIK(urdf_file.c_str(), targetXYZ, targetRPY, outjoints) ||
                    outjoints.size() != 5) continue;
                // Blocks lie parallel to the board edges.
                if (square_fingers(outjoints) && usable_solution(outjoints, targetXYZ, tool, centre)) {
                    cout << targetXYZ[0] << " , " << targetXYZ[1] << " , " << targetXYZ[2]
                         << "\troll " << roll << " tool " << tool << endl;
                    solved = true;
                    break;
                }
            }
        }
        if (!solved) {
            std::cerr << "No IK solution for requested target" << std::endl;
            return true;
        }
        // 打印反解结果
        cout << "--------- Ik ---------" << a << "--------- Ik ---------" << endl;
        for (int i = 0; i < 5; i++) cout << (outjoints.at(i) * RA2DE) + 90 << ",";
        a++;
        response->joint1 = (outjoints.at(0) * RA2DE) + 90;
        response->joint2 = (outjoints.at(1) * RA2DE) + 90;
        response->joint3 = (outjoints.at(2) * RA2DE) + 90;
        response->joint4 = (outjoints.at(3) * RA2DE) + 90;
        response->joint5 = (outjoints.at(4) * RA2DE) + 90;
        response->joints = {response->joint1, response->joint2, response->joint3, response->joint4, response->joint5};
        response->success = true;
        response->reason.clear();
    }
    return true;
}
int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  std::shared_ptr<rclcpp::Node> node = rclcpp::Node::make_shared("dofbot_kinemarics_server");
  urdf_file = node->declare_parameter<std::string>(
      "urdf_path", ament_index_cpp::get_package_share_directory("dofbot_moveit") + "/urdf/dofbot.urdf");
  RCLCPP_INFO(node->get_logger(), "ROS Server Starts..");
  rclcpp::sleep_for(std::chrono::milliseconds(3000));
  RCLCPP_INFO(node->get_logger(), "ROS Waiting1..");
  rclcpp::sleep_for(std::chrono::milliseconds(3000));
  RCLCPP_INFO(node->get_logger(), "ROS Waiting2..");
  rclcpp::sleep_for(std::chrono::milliseconds(3000));
  RCLCPP_INFO(node->get_logger(), "ROS Waiting3..");
  rclcpp::sleep_for(std::chrono::milliseconds(3000));
  RCLCPP_INFO(node->get_logger(), "ROS Still Waiting..");
  rclcpp::Service<dofbot_info::srv::Kinemarics>::SharedPtr trial_service_ = node->create_service<dofbot_info::srv::Kinemarics>("trial_service", &srvicecallback);
  rclcpp::spin(node);
  rclcpp::shutdown();
}