"""Deterministic, no-hardware motion substitute for local and CI checks."""

from collections.abc import Mapping

from .contracts import (
    MotionAction,
    MotionCommand,
    MotionState,
    MotionStatus,
    SubstituteOutcome,
)


class SubstituteMotionExecutor:
    """Return configured statuses without importing or touching device drivers.

    Each command id is accepted at most once. A timeout is represented as
    ``unknown`` because the substitute cannot establish whether execution
    reached the device boundary.
    """

    def __init__(
        self,
        outcomes: Mapping[str, str | SubstituteOutcome] | None = None,
        *,
        service_available: bool = True,
        default_outcome: str | SubstituteOutcome = SubstituteOutcome.COMPLETED,
    ) -> None:
        self._outcomes = dict(outcomes or {})
        self._service_available = service_available
        self._default_outcome = SubstituteOutcome(default_outcome)
        self._results: dict[str, MotionStatus] = {}
        self.execution_count = 0

    def submit(self, command: MotionCommand) -> MotionStatus:
        """Return one deterministic result for ``command`` without motion."""
        if command.command_id in self._results:
            previous = self._results[command.command_id]
            state = (MotionState.UNKNOWN.value
                     if previous.state == MotionState.UNKNOWN.value
                     else MotionState.FAILED.value)
            return MotionStatus(
                command_id=command.command_id,
                state=state,
                error_code="duplicate_command_id",
                reason="command_id has already been submitted",
            )

        invalid_reason = self._validate(command)
        if invalid_reason:
            return MotionStatus(
                command_id=command.command_id,
                state=MotionState.FAILED.value,
                error_code="invalid_command",
                reason=invalid_reason,
            )

        if not self._service_available:
            outcome = SubstituteOutcome.SERVICE_UNAVAILABLE
        else:
            outcome = self._outcomes.get(command.command_id, self._default_outcome)
        status = self._status_for(command.command_id, outcome)

        self._results[command.command_id] = status
        self.execution_count += 1
        return status

    @staticmethod
    def _validate(command: MotionCommand) -> str:
        if not command.command_id:
            return "command_id is required"
        if command.action not in (MotionAction.OBSERVE.value, MotionAction.SORT.value):
            return "action must be observe or sort"
        if command.action == MotionAction.SORT.value:
            if command.pick_mm is None or not command.pick_mm.is_finite():
                return "sort requires a finite pick_mm point"
            if command.bin_id not in ("harmful", "kitchen", "recyclable", "other"):
                return "sort requires a known bin_id"
        elif command.pick_mm is not None or command.bin_id:
            return "observe does not accept pick_mm or bin_id"
        return ""

    @staticmethod
    def _status_for(
        command_id: str,
        outcome: str | SubstituteOutcome,
    ) -> MotionStatus:
        selected = SubstituteOutcome(outcome)
        if selected is SubstituteOutcome.COMPLETED:
            return MotionStatus(command_id=command_id,
                                state=MotionState.COMPLETED.value,
                                phase="returning_to_observe")
        if selected is SubstituteOutcome.FAILED:
            return MotionStatus(command_id=command_id,
                                state=MotionState.FAILED.value,
                                error_code="substitute_failure",
                                reason="substitute returned a failed result")
        if selected is SubstituteOutcome.UNKNOWN:
            return MotionStatus(command_id=command_id,
                                state=MotionState.UNKNOWN.value,
                                error_code="substitute_unknown",
                                reason="substitute cannot establish execution state")
        if selected is SubstituteOutcome.SERVICE_UNAVAILABLE:
            return MotionStatus(command_id=command_id,
                                state=MotionState.FAILED.value,
                                error_code="service_unavailable",
                                reason="substitute motion service is unavailable")
        if selected is SubstituteOutcome.TIMEOUT:
            return MotionStatus(command_id=command_id,
                                state=MotionState.UNKNOWN.value,
                                error_code="timeout",
                                reason="substitute motion request timed out")
        raise ValueError(f"unsupported substitute outcome: {outcome}")
