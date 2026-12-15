"""Move a whole saved model by a vector (preview, then a new file version), with its supports and loads.

A write runs as a background job like the combination factors (src/llsm/combinations): the apply tool waits as long
as one tool call allows and returns the result when it is done in time; otherwise the chat asks model_move_status.
"""
from ..jobs import MAX_WAIT_S, JobBoard
from .apply import apply_move, preview_move
from .plan import MoveRequest

__all__ = ["MAX_WAIT_S", "MoveRequest", "apply_move", "jobs", "preview_move"]

jobs = JobBoard(
    "move",
    busy_message="A model is already being moved (job {id}, {model}); wait for it with model_move_status.",
    running_message="SCIA's batch tool is still writing the moved model. Call model_move_status with this job "
                    "again; do not start another move.",
    failed_message="The move failed: {exc}",
    running_fields={"saved_by": None},
    failed_fields={"saved_by": None},
)
