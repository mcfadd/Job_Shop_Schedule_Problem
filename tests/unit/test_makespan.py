import pickle
import tracemalloc
from pathlib import Path

import numpy as np
import pytest

from JSSP.exception import InfeasibleSolutionException
from JSSP.solution._makespan import compute_machine_makespans

operation_matrices_dir = Path(__file__).parent / 'operation_matrices'

# machine makespans of the stored operation matrices
expected_machine_makespans = {
    'operation_matrix1': [
        7996.268342767385,
        8398.781671526705,
        8343.87056502593,
        6924.5613419194015,
        7787.349643580393,
        7397.651671526705,
        8520.94199359736,
        6546.192632325946,
    ],
    'operation_matrix2': [
        7164.847326846639,
        7826.668527368575,
        7298.214357227469,
        6836.4973312287375,
        6670.195475155797,
        7201.790941161678,
        6566.151253038424,
        6003.240322893379,
    ],
    'operation_matrix3': [
        5622.211909610022,
        6668.672413793104,
        6198.45099818512,
        7328.462489909265,
        5576.7756781282205,
        6459.11152450091,
        6441.177636208749,
        6614.8161680749035,
    ],
    'operation_matrix4': [
        9989.582752327537,
        10803.08454507686,
        9811.387630376317,
        7800.677606979643,
        7691.085943026534,
        10134.502752327537,
        9078.174622487135,
        9977.302745579258,
    ],
    'operation_matrix5': [
        7887.918413494386,
        8837.07330635202,
        8506.797444283055,
        7980.680300819141,
        8334.323760072528,
        7838.29338568095,
        7910.037297677689,
        7943.372792640731,
    ],
}


@pytest.mark.parametrize('name', expected_machine_makespans)
def test_makespan_integrity(csv_data, name):
    with open(operation_matrices_dir / f'{name}.pkl', 'rb') as fin:
        operation_matrix = pickle.load(fin)

    machine_makespans = compute_machine_makespans(
        operation_matrix,
        csv_data.task_processing_times_matrix,
        csv_data.sequence_dependency_matrix,
        csv_data.job_task_index_matrix,
    )

    # Makespans are sums of floating point run times, so the last bits can differ between
    # compilers and CPU architectures. 1e-9 relative is ~0.5 milliseconds on these ~8000 minute
    # makespans: far below anything a scheduling error could produce.
    np.testing.assert_allclose(np.asarray(machine_makespans), expected_machine_makespans[name], rtol=1e-9, atol=0)


def test_infeasible_solution_does_not_leak(csv_data, infeasible_operations):
    def reject_repeatedly(times):
        for _ in range(times):
            with pytest.raises(InfeasibleSolutionException):
                compute_machine_makespans(
                    infeasible_operations,
                    csv_data.task_processing_times_matrix,
                    csv_data.sequence_dependency_matrix,
                    csv_data.job_task_index_matrix,
                )

    reject_repeatedly(10)  # warm up, so one-time allocations are not counted
    tracemalloc.start()
    try:
        before, _ = tracemalloc.get_traced_memory()
        reject_repeatedly(2000)
        after, _ = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    # The work arrays for this instance are about 4 KB per call. Leaking them on every
    # rejected solution, as the code used to, would grow memory by about 8 MB here.
    assert after - before < 200_000, 'memory grew while rejecting infeasible solutions'
