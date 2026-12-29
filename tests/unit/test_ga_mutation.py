"""
The two mutations of the genetic algorithm: one puts an operation on any of its machines with the same probability,
the other moves an operation to another place in the list without breaking the order within its job.
"""

import numpy as np
import pytest

from JSSP import FJSData, SolutionFactory
from JSSP._rng import Rng
from JSSP.genetic_algorithm._ga_helpers import _change_machine, _move_operation, crossover
from JSSP.solution import Solution
from tests.util import fjs_data

# job 0 has one task, which three of the four machines can run. job 1 has one task on the machine that is left.
THREE_OF_FOUR_MACHINES = '2 4\n1 3 1 5 2 5 3 5\n1 1 4 5\n'

# job 0: tasks 0, 1 and 2 in this order. job 1: tasks 0 and 1. job 2: one task. All on the only machine.
SIX_TASKS = '3 1\n3 1 1 1 1 1 1 1 1 1\n2 1 1 1 1 1 1\n1 1 1 1\n'


def read(tmp_path, text):
    file = tmp_path / 'instance.fjs'
    file.write_text(text)
    return FJSData(file)


def test_every_machine_of_a_task_is_equally_likely(tmp_path):
    """
    A row of usable_machines_matrix has the three machines of the task four times: [0, 1, 2, 0]. Drawing from that row
    gave machine 0 half of the time and the others a quarter each.
    """
    data = read(tmp_path, THREE_OF_FOUR_MACHINES)
    rng = Rng(1)
    draws = 3000
    machines_of_job_0 = []
    machines_of_job_1 = set()
    changed_rows = 0

    for _ in range(draws):
        operations = np.array([[0, 0, 0, 0], [1, 0, 0, 3]], dtype=np.intc)
        _change_machine(operations, data.job_task_index_matrix, data.task_processing_times_matrix, rng)
        assert operations[:, :3].tolist() == [[0, 0, 0], [1, 0, 0]]
        machines_of_job_0.append(int(operations[0, 3]))
        machines_of_job_1.add(int(operations[1, 3]))
        changed_rows += int(operations[0, 3]) != 0

    assert machines_of_job_1 == {3}
    assert set(machines_of_job_0) == {0, 1, 2}
    # The seed makes the counts the same in every run. Each row is drawn half of the time, and a third of the draws of
    # the first row give machine 1 and machine 2 each: 500 of 3000. A quarter of them would be 375.
    assert 450 < machines_of_job_0.count(1) < 550
    assert 450 < machines_of_job_0.count(2) < 550
    assert changed_rows == machines_of_job_0.count(1) + machines_of_job_0.count(2)


def single_moves(rows):
    """Every list that comes from moving one operation to another place while each job stays in its order."""
    moves = set()
    for row, operation in enumerate(rows):
        without = rows[:row] + rows[row + 1 :]
        for place in range(len(rows)):
            moved = without[:place] + [operation] + without[place:]
            in_order = all(
                [sequence for job_id, _, sequence, _ in moved if job_id == job]
                == sorted(sequence for job_id, _, sequence, _ in moved if job_id == job)
                for job in {operation[0] for operation in moved}
            )
            if moved != rows and in_order:
                moves.add(tuple(map(tuple, moved)))
    return moves


@pytest.mark.parametrize(
    'rows',
    [
        pytest.param([[0, 0, 0, 0], [1, 0, 0, 0], [0, 1, 1, 0], [2, 0, 0, 0], [1, 1, 1, 0], [0, 2, 2, 0]], id='mixed'),
        pytest.param([[2, 0, 0, 0], [0, 0, 0, 0], [0, 1, 1, 0], [0, 2, 2, 0], [1, 0, 0, 0], [1, 1, 1, 0]], id='blocks'),
        pytest.param(
            [[1, 0, 0, 0], [1, 1, 1, 0], [0, 0, 0, 0], [0, 1, 1, 0], [0, 2, 2, 0], [2, 0, 0, 0]], id='free-end'
        ),
    ],
)
def test_move_reaches_every_place_that_keeps_the_jobs_in_order_and_no_other(tmp_path, rows):
    data = read(tmp_path, SIX_TASKS)
    Solution(data, np.array(rows, dtype=np.intc))  # the list to start from is feasible
    expected = single_moves(rows)
    rng = Rng(2)
    reached = set()

    for _ in range(600):
        operations = np.array(rows, dtype=np.intc)
        _move_operation(operations, rng)
        reached.add(tuple(map(tuple, operations.tolist())))

    # An operation that sits between the one before and the one after it in its job has no other place, and stays.
    stays = any(
        row > 0 and row < len(rows) - 1 and rows[row - 1][0] == rows[row][0] == rows[row + 1][0]
        for row in range(len(rows))
    )
    assert reached - {tuple(map(tuple, rows))} == expected
    assert (tuple(map(tuple, rows)) in reached) == stays
    for moved in reached:
        Solution(data, np.array(moved, dtype=np.intc))


def test_operations_with_the_same_sequence_number_can_pass_each_other(tmp_path):
    """Two tasks of a job with the same sequence number may run in any order, a csv instance can have such tasks."""
    rows = [[0, 0, 0, 0], [0, 1, 0, 0], [0, 2, 1, 0]]
    rng = Rng(3)
    reached = set()

    for _ in range(100):
        operations = np.array(rows, dtype=np.intc)
        _move_operation(operations, rng)
        reached.add(tuple(map(tuple, operations.tolist())))

    assert reached == {((0, 1, 0, 0), (0, 0, 0, 0), (0, 2, 1, 0)), ((0, 0, 0, 0), (0, 1, 0, 0), (0, 2, 1, 0))}


def test_single_operation_stays(tmp_path):
    operations = np.array([[0, 0, 0, 0]], dtype=np.intc)

    _move_operation(operations, Rng(4))

    assert operations.tolist() == [[0, 0, 0, 0]]


@pytest.mark.parametrize('instance', ['Brandimarte_Mk01', 'Hurink_vdata_la05', 'Dauzere_02a'])
def test_children_with_both_mutations_are_solutions(instance):
    """The crossover does not use the constructor of Solution, the checks are those of the makespan evaluation."""
    data = FJSData(next(fjs_data.rglob(f'{instance}.fjs')))
    population = SolutionFactory(data, seed=5).get_n_solutions(20)
    rng = Rng(6)
    all_operations = sorted(population[0].operation_2d_array[:, :3].tolist())
    changed = 0

    for parent1, parent2 in zip(population, population[1:], strict=False):
        child = crossover(parent1, parent2, 1.0, data.job_task_index_matrix, data.usable_machines_matrix, rng)
        without_mutation = crossover(parent1, parent2, 0.0, data.job_task_index_matrix, None, rng)

        assert sorted(child.operation_2d_array[:, :3].tolist()) == all_operations
        assert Solution(data, child.operation_2d_array.copy()).makespan == child.makespan
        for job_id, task_id, _, machine in child.operation_2d_array.tolist():
            assert machine in data.get_job(job_id).get_task(task_id).get_usable_machines()
        # a child without mutation has every operation on the machine of one of its parents
        machines = {(job, task): machine for job, task, _, machine in without_mutation.operation_2d_array.tolist()}
        for parent_operations in (parent1.operation_2d_array.tolist(), parent2.operation_2d_array.tolist()):
            for job, task, _, machine in parent_operations:
                if machines.get((job, task)) == machine:
                    del machines[(job, task)]
        assert machines == {}
        changed += child != parent1 and child != parent2

    assert changed == len(population) - 1
