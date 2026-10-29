import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
import sys
import unittest

from dofbot_sorting.contracts import MotionState
from dofbot_sorting.main import main
from dofbot_sorting.runtime import NoMotionApplication
from dofbot_sorting.substitute import SubstituteMotionExecutor


class SubstituteMotionTests(unittest.TestCase):
    def test_default_observe_request_completes_without_device_access(self):
        executor = SubstituteMotionExecutor()
        app = NoMotionApplication(executor)

        status = app.handle_request({"command_id": "observe-1", "action": "observe"})

        self.assertEqual(status.state, MotionState.COMPLETED.value)
        self.assertEqual(status.command_id, "observe-1")
        self.assertEqual(executor.execution_count, 1)

    def test_substitute_outcomes_are_visible_to_the_caller(self):
        cases = {
            "service-unavailable": ("service_unavailable", MotionState.FAILED,
                                    "service_unavailable"),
            "timeout": ("timeout", MotionState.UNKNOWN, "timeout"),
            "failed": ("failed", MotionState.FAILED, "substitute_failure"),
            "unknown": ("unknown", MotionState.UNKNOWN, "substitute_unknown"),
        }

        for command_id, (outcome, expected_state, expected_error) in cases.items():
            with self.subTest(outcome=outcome):
                executor = SubstituteMotionExecutor(outcomes={command_id: outcome})
                status = NoMotionApplication(executor).handle_request(
                    {"command_id": command_id, "action": "observe"}
                )

                self.assertEqual(status.state, expected_state.value)
                self.assertEqual(status.error_code, expected_error)
                self.assertEqual(executor.execution_count, 1)

    def test_unavailable_service_can_be_selected_as_a_substitute_condition(self):
        executor = SubstituteMotionExecutor(service_available=False)

        status = NoMotionApplication(executor).handle_request(
            {"command_id": "unavailable", "action": "observe"}
        )

        self.assertEqual(status.state, MotionState.FAILED.value)
        self.assertEqual(status.error_code, "service_unavailable")

    def test_duplicate_command_id_is_rejected_without_a_second_execution(self):
        executor = SubstituteMotionExecutor()
        app = NoMotionApplication(executor)
        request = {"command_id": "same-command", "action": "observe"}

        first = app.handle_request(request)
        duplicate = app.handle_request(request)

        self.assertEqual(first.state, MotionState.COMPLETED.value)
        self.assertEqual(duplicate.state, MotionState.FAILED.value)
        self.assertEqual(duplicate.error_code, "duplicate_command_id")
        self.assertEqual(executor.execution_count, 1)

    def test_sort_requires_a_pick_point_and_bin(self):
        executor = SubstituteMotionExecutor()

        status = NoMotionApplication(executor).handle_request(
            {"command_id": "sort-1", "action": "sort"}
        )

        self.assertEqual(status.state, MotionState.FAILED.value)
        self.assertEqual(status.error_code, "invalid_command")
        self.assertEqual(executor.execution_count, 0)

    def test_partial_cli_pick_point_is_reported_as_an_invalid_command(self):
        output = StringIO()

        with redirect_stdout(output):
            exit_code = main(["--action", "sort", "--pick-x-mm", "10"])

        self.assertEqual(exit_code, 0)
        status = json.loads(output.getvalue())
        self.assertEqual(status["state"], MotionState.FAILED.value)
        self.assertEqual(status["error_code"], "invalid_command")


class NoMotionStartupTests(unittest.TestCase):
    def test_module_startup_returns_one_json_status_without_device_imports(self):
        package_root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [sys.executable, "-m", "dofbot_sorting"],
            cwd=package_root,
            env={"PATH": str(Path(sys.executable).parent),
                 "PYTHONPATH": str(package_root),
                 "PYTHONNOUSERSITE": "1"},
            capture_output=True,
            text=True,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["state"], MotionState.COMPLETED.value)

        probe = subprocess.run(
            [sys.executable, "-c", (
                "import sys; import dofbot_sorting; "
                "print(any(name in sys.modules for name in ('Arm_Lib', 'cv2', 'rclpy')))"
            )],
            cwd=package_root,
            env={"PATH": str(Path(sys.executable).parent),
                 "PYTHONPATH": str(package_root),
                 "PYTHONNOUSERSITE": "1"},
            capture_output=True,
            text=True,
        )
        self.assertEqual(probe.returncode, 0, probe.stderr)
        self.assertEqual(probe.stdout.strip(), "False")
