cmake_minimum_required(VERSION 3.8)
project(dofbot_info)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

# find dependencies
find_package(ament_cmake REQUIRED)
find_package(action_msgs REQUIRED)
find_package(rosidl_default_generators REQUIRED)
# uncomment the following section in order to fill in
# further dependencies manually.
# find_package(<dependency> REQUIRED)
rosidl_generate_interfaces(${PROJECT_NAME}
  "msg/PointMm.msg"
  "msg/Detection.msg"
  "msg/BatchEvent.msg"
  "msg/DeviceReadiness.msg"
  "srv/Kinemarics.srv"
  "srv/Scan.srv"
  "srv/ScanHold.srv"
  "srv/BatchControl.srv"
  "srv/BatchStatus.srv"
  "srv/SessionHeartbeat.srv"
  "srv/ControlRequestStatus.srv"
  "srv/ControlRequestResolve.srv"
  "srv/ControlSession.srv"
  "srv/RuntimeReadiness.srv"
  "action/Motion.action"
  DEPENDENCIES action_msgs
)

ament_export_dependencies(action_msgs rosidl_default_runtime)

if(BUILD_TESTING)
  find_package(ament_lint_auto REQUIRED)
  # the following line skips the linter which checks for copyrights
  # comment the line when a copyright and license is added to all source files
  set(ament_cmake_copyright_FOUND TRUE)
  # the following line skips cpplint (only works in a git repo)
  # comment the line when this package is in a git repo and when
  # a copyright and license is added to all source files
  set(ament_cmake_cpplint_FOUND TRUE)
  ament_lint_auto_find_test_dependencies()
endif()

ament_package()
