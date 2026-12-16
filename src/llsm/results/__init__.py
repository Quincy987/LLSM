"""Results per load case at a point of a saved model, and a combination key summed there (Geert's start for IDEA).

The calculation runs as a background job like the other saved-model writes: the tool waits as long as one tool call
allows and returns the result when it is done in time; otherwise the chat asks results_at_point_status.
"""
from ..jobs import MAX_WAIT_S, JobBoard
from .point import PointRequest, check, results_at_point

__all__ = ["MAX_WAIT_S", "PointRequest", "check", "jobs", "results_at_point"]

jobs = JobBoard(
    "results",
    busy_message="Results are already being calculated (job {id}, {model}); wait for it with results_at_point_status.",
    running_message="SCIA's batch tool is still calculating the copy. Call results_at_point_status with this job "
                    "again; do not start another calculation.",
    failed_message="The calculation failed: {exc}",
    running_fields={"saved_by": None},
    failed_fields={"saved_by": None},
)
