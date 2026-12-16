"""Copy a pile of a saved model (its member, beddings, end supports and hinges) to new places, as a new file version.

A write runs as a background job like the move (src/llsm/move): the apply tool waits as long as one tool call allows
and returns the result when it is done in time; otherwise the chat asks pile_copy_status.
"""
from ..jobs import MAX_WAIT_S, JobBoard
from .apply import apply_copy, preview_copy
from .plan import PileCopyRequest

__all__ = ["MAX_WAIT_S", "PileCopyRequest", "apply_copy", "jobs", "preview_copy"]

jobs = JobBoard(
    "pile_copy",
    busy_message="Piles are already being copied (job {id}, {model}); wait for it with pile_copy_status.",
    running_message="SCIA's batch tool is still writing the copied piles. Call pile_copy_status with this job "
                    "again; do not start another copy.",
    failed_message="The pile copy failed: {exc}",
    running_fields={"saved_by": None},
    failed_fields={"saved_by": None},
)
