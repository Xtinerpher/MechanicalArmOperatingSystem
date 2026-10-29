"""Command-line no-motion entry point for package smoke checks."""

import argparse
import json
from typing import Sequence

from .contracts import (
    MotionAction,
    MotionCommand,
    MotionState,
    MotionStatus,
    PointMm,
    SubstituteOutcome,
)
from .runtime import NoMotionApplication
from .substitute import SubstituteMotionExecutor


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--command-id", default="smoke-observe")
    parser.add_argument("--action", choices=[action.value for action in MotionAction],
                        default=MotionAction.OBSERVE.value)
    parser.add_argument("--outcome", choices=[outcome.value for outcome in SubstituteOutcome],
                        default=SubstituteOutcome.COMPLETED.value)
    parser.add_argument("--pick-x-mm", type=float)
    parser.add_argument("--pick-y-mm", type=float)
    parser.add_argument("--pick-z-mm", type=float)
    parser.add_argument("--bin-id", default="")
    args = parser.parse_args(argv)

    pick_values = (args.pick_x_mm, args.pick_y_mm, args.pick_z_mm)
    if any(value is not None for value in pick_values) and not all(
        value is not None for value in pick_values
    ):
        status = MotionStatus(
            command_id=args.command_id,
            state=MotionState.FAILED.value,
            error_code="invalid_command",
            reason="pick-x/y/z-mm must be provided together",
        )
    else:
        if all(value is not None for value in pick_values):
            pick_mm = PointMm(*pick_values)
        else:
            pick_mm = None
        status = NoMotionApplication(SubstituteMotionExecutor(
            outcomes={args.command_id: args.outcome}
        )).handle_request(MotionCommand(args.command_id, args.action, pick_mm, args.bin_id))
    print(json.dumps(status.as_dict(), sort_keys=True))
    return 0
