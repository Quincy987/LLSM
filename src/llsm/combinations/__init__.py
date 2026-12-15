"""Change the factors of load combinations the engineer made in a saved model (preview, then a new file version).

A write runs as a background job: on a model of several hundred MB SCIA's batch tool takes longer than one
tool call may last (docs/verify/combination-edit.md). The apply tool waits for it as long as a call allows and
returns the result when it is done in time; otherwise the chat asks combination_factors_status.
"""
from ..jobs import JobBoard
from .apply import apply_factors, preview_factors
from .plan import FactorRequest

__all__ = ["FactorRequest", "apply_factors", "jobs", "preview_factors"]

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
