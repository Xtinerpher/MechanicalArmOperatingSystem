#include <cmath>
#include <exception>
#include <memory>
#include <string>
#include <vector>

#include <ament_index_cpp/get_package_share_directory.hpp>
#include <rclcpp/rclcpp.hpp>

#include "dofbot_info/srv/kinemarics.hpp"
#include "dofbot_kinemarics.h"

namespace
{

using Kinemarics = dofbot_info::srv::Kinemarics;
constexpr double kRadiansToDegrees = 180.0 / M_PI;
constexpr double kDegreesToRadians = M_PI / 180.0;
const std::string kUrdfFile =
  ament_index_cpp::get_package_share_directory("dofbot_moveit") + "/urdf/dofbot.urdf";
Dofbot dofbot;

bool all_finite(const std::vector<double> & values)
{
  for (const double value : values) {
    if (!std::isfinite(value)) {
      return false;
    }
  }
  return true;
}

void fail(Kinemarics::Response & response, const std::string & reason)
{
  response.success = false;
  response.reason = reason;
  response.joints.clear();
}

void service_callback(
  const std::shared_ptr<Kinemarics::Request> request,
  std::shared_ptr<Kinemarics::Response> response)
{
  try {
    if (request->kin_name == "fk") {
      const std::vector<double> servo_joints{
        request->cur_joint1, request->cur_joint2, request->cur_joint3,
        request->cur_joint4, request->cur_joint5};
      if (!all_finite(servo_joints)) {
        fail(*response, "fk request contains a non-finite joint");
        return;
      }

      std::vector<double> model_joints;
      std::vector<double> pose;
      for (const double joint : servo_joints) {
        model_joints.push_back((joint - 90.0) * kDegreesToRadians);
      }
      if (!dofbot.dofbot_getFK(kUrdfFile.c_str(), model_joints, pose) || pose.size() != 6) {
        fail(*response, "forward kinematics did not return a six-value pose");
        return;
      }
      if (!all_finite(pose)) {
        fail(*response, "forward kinematics returned a non-finite pose");
        return;
      }
      response->x = pose[0];
      response->y = pose[1];
      response->z = pose[2];
      response->roll = pose[3];
      response->pitch = pose[4];
      response->yaw = pose[5];
      response->success = true;
      response->reason.clear();
      return;
    }

    if (request->kin_name == "ik") {
      const std::vector<double> request_values{
        request->tar_x, request->tar_y, request->tar_z,
        request->roll, request->pitch, request->yaw};
      if (!all_finite(request_values)) {
        fail(*response, "ik request contains a non-finite value");
        return;
      }

      // The course solver consumes metres and radians.  Its tool offset and
      // fallback pose are retained here; the application owns the mm/servo
      // boundary and validates the returned servo-degree vector.
      const double tool_param = 0.12;
      double roll = request->roll * kRadiansToDegrees;
      const double pitch = request->pitch;
      const double yaw = request->yaw;
      const double init_angle = std::atan2(request->tar_x, request->tar_y);
      const double dist = tool_param * std::sin((180.0 + roll) * kDegreesToRadians);
      const double distance = std::hypot(request->tar_x, request->tar_y) - dist;
      double x = distance * std::sin(init_angle);
      double y = distance * std::cos(init_angle);
      double z = tool_param * std::cos((180.0 + roll) * kDegreesToRadians);
      if (request->tar_z >= 0.2) {
        x = request->tar_x;
        y = request->tar_y;
        z = request->tar_z;
        roll = -90.0;
      }

      std::vector<double> target_xyz{x, y, z};
      std::vector<double> target_rpy{
        roll * kDegreesToRadians, pitch, yaw};
      std::vector<double> model_joints;
      if (!dofbot.dofbot_getIK(kUrdfFile.c_str(), target_xyz, target_rpy, model_joints)) {
        fail(*response, "inverse kinematics reported no solution");
        return;
      }
      if (model_joints.size() != 5 || !all_finite(model_joints)) {
        fail(*response, "inverse kinematics returned an invalid joint vector");
        return;
      }

      response->joints.clear();
      for (const double joint : model_joints) {
        response->joints.push_back((joint * kRadiansToDegrees) + 90.0);
      }
      if (!all_finite(response->joints)) {
        fail(*response, "inverse kinematics returned a non-finite servo angle");
        return;
      }
      response->joint1 = response->joints[0];
      response->joint2 = response->joints[1];
      response->joint3 = response->joints[2];
      response->joint4 = response->joints[3];
      response->joint5 = response->joints[4];
      response->success = true;
      response->reason.clear();
      return;
    }

    fail(*response, "kin_name must be fk or ik");
  } catch (const std::exception & error) {
    fail(*response, std::string("kinematics exception: ") + error.what());
  } catch (...) {
    fail(*response, "kinematics failed with an unknown exception");
  }
}

}  // namespace

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  auto node = std::make_shared<rclcpp::Node>("dofbot_kinemarics_server");
  RCLCPP_INFO(node->get_logger(), "Dofbot kinematics service is ready");
  // Keep the historical endpoint while the sorting application uses the
  // explicit kinematics name.  Both share the same checked callback.
  auto kinematics_service = node->create_service<Kinemarics>("kinematics", &service_callback);
  auto legacy_service = node->create_service<Kinemarics>("trial_service", &service_callback);
  (void)kinematics_service;
  (void)legacy_service;
  rclcpp::spin(node);
  rclcpp::shutdown();
  return 0;
}
