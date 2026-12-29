from collections.abc import Sequence

from .._types import FloatArray, IntcArray

# The makespans of the machines come as a memory view of Cython, which is registered as a Sequence.
def compute_machine_makespans(
    operation_2d_array: IntcArray,
    task_processing_times_matrix: FloatArray,
    sequence_dependency_matrix: IntcArray,
    job_task_index_matrix: IntcArray,
) -> Sequence[float]: ...
def compute_machine_makespans_and_makespan(
    operation_2d_array: IntcArray,
    task_processing_times_matrix: FloatArray,
    sequence_dependency_matrix: IntcArray,
    job_task_index_matrix: IntcArray,
) -> tuple[Sequence[float], float]: ...
