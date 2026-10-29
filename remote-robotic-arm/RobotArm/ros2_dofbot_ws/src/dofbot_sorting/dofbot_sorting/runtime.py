"""Application boundary used for no-motion startup and substitute checks."""

from collections.abc import Mapping
from typing import Any

from .contracts import MotionCommand, MotionStatus
from .substitute import SubstituteMotionExecutor


class NoMotionApplication:
    """Handle one logical motion request through an injected executor."""

    def __init__(self, executor: SubstituteMotionExecutor | None = None) -> None:
        self.executor = executor or SubstituteMotionExecutor()

    def handle_request(self, request: MotionCommand | Mapping[str, Any]) -> MotionStatus:
        if isinstance(request, MotionCommand):
            command = request
        else:
            command = MotionCommand.from_mapping(request)
        return self.executor.submit(command)
