"""
Solution rejects an operation list that is not a schedule of the instance: an operation on a machine that cannot run
it, an operation that is there twice in place of another one, and a job, task or machine that does not exist.
"""

import numpy as np
import pandas as pd
import pytest

from JSSP import FJSData, SolutionFactory, SpreadsheetData
from JSSP.exception import InfeasibleSolutionException
from JSSP.solution import Solution
from JSSP.solution._makespan import compute_machine_makespans
from tests.util import fjs_data

# job 0: task 0 on machine 0 (3 minutes) or machine 1 (5 minutes), then task 1 on machine 1 (2 minutes)
# job 1: task 0 on machine 1 (4 minutes)
THREE_TASKS = '2 2\n2 2 1 3 2 5 1 2 2\n1 1 2 4\n'

FEASIBLE = [[0, 0, 0, 0], [0, 1, 1, 1], [1, 0, 0, 1]]


@pytest.fixture
def three_tasks(tmp_path):
    file = tmp_path / 'three_tasks.fjs'
    file.write_text(THREE_TASKS)
    return FJSData(file)


def operations(rows):
    return np.array(rows, dtype=np.intc)


def test_feasible_operation_list_is_accepted(three_tasks):
    solution = Solution(three_tasks, operations(FEASIBLE))

    assert list(solution.machine_makespans) == [3, 9]
    assert solution.makespan == 9


def test_other_machine_of_a_task_is_accepted(three_tasks):
    assert Solution(three_tasks, operations([[0, 0, 0, 1], [0, 1, 1, 1], [1, 0, 0, 1]])).makespan == 5 + 2 + 4


@pytest.mark.parametrize(
    'rows, problem',
    [
        pytest.param(
            [[0, 0, 0, 0], [0, 1, 1, 0], [1, 0, 0, 1]], r'Job 0 task 1 cannot run on machine 0 \(row 1\)', id='machine'
        ),
        pytest.param(
            [[0, 0, 0, 0], [0, 1, 1, 1], [1, 0, 0, 0]],
            r'Job 1 task 0 cannot run on machine 0 \(row 2\)',
            id='machine-2',
        ),
        pytest.param(
            [[0, 0, 0, 0], [0, 0, 0, 0], [1, 0, 0, 1]],
            r'Job 0 task 0 is scheduled more than once \(row 1\)',
            id='twice',
        ),
        pytest.param(
            [[0, 0, 0, 0], [0, 1, 1, 1], [0, 0, 0, 1]],
            r'Job 0 task 0 is scheduled more than once \(row 2\)',
            id='twice-on-another-machine',
        ),
        pytest.param([[0, 0, 0, 0], [0, 1, 1, 1], [1, 1, 1, 1]], r'Job 1 has no task 1 \(row 2\)', id='unknown-task'),
        pytest.param([[0, 0, 0, 0], [0, 1, 1, 1], [1, 2, 0, 1]], r'Job 1 has no task 2 \(row 2\)', id='task-too-high'),
        pytest.param(
            [[0, 0, 0, 0], [0, 1, 1, 1], [1, -1, 0, 1]], r'Job 1 has no task -1 \(row 2\)', id='negative-task'
        ),
        pytest.param([[0, 0, 0, 0], [0, 1, 1, 1], [2, 0, 0, 1]], r'Job 2 has no task 0 \(row 2\)', id='unknown-job'),
        pytest.param([[0, 0, 0, 0], [0, 1, 1, 1], [-1, 0, 0, 1]], r'Job -1 has no task 0 \(row 2\)', id='negative-job'),
        pytest.param(
            [[0, 0, 0, 0], [0, 1, 1, 1], [1, 0, 0, 2]],
            r'Job 1 task 0 is on machine 2, which does not exist \(row 2\)',
            id='unknown-machine',
        ),
        pytest.param(
            [[0, 0, 0, 0], [0, 1, 1, 1], [1, 0, 0, -1]],
            r'Job 1 task 0 is on machine -1, which does not exist \(row 2\)',
            id='negative-machine',
        ),
    ],
)
def test_operation_list_that_is_not_a_schedule(three_tasks, rows, problem):
    with pytest.raises(InfeasibleSolutionException, match=problem):
        Solution(three_tasks, operations(rows))

    with pytest.raises(InfeasibleSolutionException, match=problem):
        compute_machine_makespans(
            operations(rows),
            three_tasks.task_processing_times_matrix,
            three_tasks.sequence_dependency_matrix,
            three_tasks.job_task_index_matrix,
        )


def test_machine_that_cannot_run_the_operation_on_mk01():
    """The run time of such an operation counted as -1 minute, which gave schedules that were too short."""
    data = FJSData(fjs_data / 'Brandimarte/Brandimarte_Mk01.fjs')
    rows = SolutionFactory(data, seed=0).get_solution().operation_2d_array.copy()
    assert list(data.get_job(0).get_task(0).usable_machines) == [0, 2]
    row = next(i for i in range(rows.shape[0]) if rows[i, 0] == 0 and rows[i, 1] == 0)
    rows[row, 3] = 1

    with pytest.raises(InfeasibleSolutionException, match='Job 0 task 0 cannot run on machine 1'):
        Solution(data, rows)


def test_every_wrong_machine_is_found_with_setup_times():
    """The first operation on a machine has no setup, the later ones have one: the check must not depend on that."""
    data = SpreadsheetData(
        pd.DataFrame({'': ['0_0', '1_0'], '0_0': [0, 5], '1_0': [5, 0]}),
        pd.DataFrame({'Machine': [0, 1], 'RunSpeed': [10, 10]}),
        pd.DataFrame(
            {'Job': [0, 1], 'Task': 0, 'Sequence': 0, 'Usable_Machines': ['[0]', '[0 1]'], 'Pieces': [100, 200]}
        ),
    )

    assert Solution(data, operations([[1, 0, 0, 1], [0, 0, 0, 0]])).makespan == 20
    for rows in ([[0, 0, 0, 1], [1, 0, 0, 1]], [[1, 0, 0, 1], [0, 0, 0, 1]]):
        with pytest.raises(InfeasibleSolutionException, match='Job 0 task 0 cannot run on machine 1'):
            Solution(data, operations(rows))
