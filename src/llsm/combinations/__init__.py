"""Change the factors of load combinations the engineer made in a saved model (preview, then a new file version).

A write runs as a background job: on bridge N01 (770 MB) the write and the read-back took 142-170 s, close to the
240 s one tool call may wait, and a slower disk or a larger model takes longer (docs/verify/combination-edit.md).
The apply tool waits for it as long as a call allows and returns the result when it is done in time; otherwise
the chat asks combination_factors_status.
"""
from ..jobs import MAX_WAIT_S, JobBoard
from .apply import apply_factors, preview_factors
from .plan import FactorRequest

__all__ = ["MAX_WAIT_S", "FactorRequest", "apply_factors", "jobs", "preview_factors"]

jobs = JobBoard(
    "factors",
    busy_message="Combination factors are already being written (job {id}, {model}); wait for it with "
                 "combination_factors_status.",
    running_message="SCIA's batch tool is still writing the new file. Call combination_factors_status with this "
                    "job again; do not start another change.",
    failed_message="The change failed: {exc}",
    running_fields={"saved_by": None},
    failed_fields={"saved_by": None},
)
