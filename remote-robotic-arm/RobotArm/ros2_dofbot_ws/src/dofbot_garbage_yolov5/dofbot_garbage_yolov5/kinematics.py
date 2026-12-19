import math

from .garbage_grap import validate_joints


class KinematicsClient:
    def __init__(self, node, service_name="trial_service", timeout_sec=5.0):
        from dofbot_info.srv import Kinemarics
        self.node = node
        self.timeout_sec = timeout_sec
        self.client = node.create_client(Kinemarics, service_name)
        self.request_type = Kinemarics.Request

    def solve(self, x, y):
        import rclpy

        if not all(math.isfinite(value) for value in (x, y)) or y <= 0:
            raise ValueError("Expected a finite target in front of the arm, in metres")
        if not self.client.wait_for_service(timeout_sec=self.timeout_sec):
            raise RuntimeError("Kinematics service trial_service is unavailable")
        request = self.request_type()
        request.kin_name = "ik"
        request.tar_x, request.tar_y, request.tar_z = float(x), float(y), 0.0
        future = self.client.call_async(request)
        rclpy.spin_until_future_complete(self.node, future, timeout_sec=self.timeout_sec)
        if not future.done():
            self.client.remove_pending_request(future)
            future.cancel()
            raise RuntimeError("Kinematics service timed out")
        if future.exception() is not None:
            raise RuntimeError("Kinematics service failed") from future.exception()
        response = future.result()
        try:
            return validate_joints([
                response.joint1, response.joint2, response.joint3,
                response.joint4, response.joint5,
            ])
        except ValueError as exc:
            raise ValueError(f"Target ({x:.3f}, {y:.3f}) m has no usable IK solution") from exc
