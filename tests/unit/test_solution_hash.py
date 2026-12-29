"""
Solution has a hash that agrees with ==, so it can be put in a set. Both look at the operations only, and those do not
change after a Solution is made.
"""

import copy
import pickle

import numpy as np
import pytest

from JSSP import FJSData
from JSSP.genetic_algorithm import GeneticAlgorithmAgent
from JSSP.solution import Solution, SolutionFactory
from JSSP.tabu_search import TabuSearchAgent

# job 0: task 0 on machine 0 (3 minutes) or machine 1 (5 minutes), then task 1 on machine 1 (2 minutes)
# job 1: task 0 on machine 1 (4 minutes)
THREE_TASKS = '2 2\n2 2 1 3 2 5 1 2 2\n1 1 2 4\n'

ROWS = [[0, 0, 0, 0], [0, 1, 1, 1], [1, 0, 0, 1]]
OTHER_ROWS = [[0, 0, 0, 1], [0, 1, 1, 1], [1, 0, 0, 1]]


@pytest.fixture
def three_tasks(tmp_path):
    file = tmp_path / 'three_tasks.fjs'
    file.write_text(THREE_TASKS)
    return FJSData(file)


def operations(rows):
    return np.array(rows, dtype=np.intc)


def test_equal_solutions_have_the_same_hash(three_tasks):
    solution = Solution(three_tasks, operations(ROWS))
    equal = Solution(three_tasks, operations(ROWS))

    assert solution == equal
    assert hash(solution) == hash(equal)
    assert hash(solution) == hash(solution)


def test_solutions_in_a_set(three_tasks):
    solution = Solution(three_tasks, operations(ROWS))
    equal = Solution(three_tasks, operations(ROWS))
    other = Solution(three_tasks, operations(OTHER_ROWS))

    solutions = {solution, equal, other}

    assert len(solutions) == 2
    assert equal in solutions
    assert Solution(three_tasks, operations(OTHER_ROWS)) in solutions
    assert Solution(three_tasks, operations([ROWS[2], ROWS[0], ROWS[1]])) not in solutions


def test_solution_as_key_of_a_dict(three_tasks):
    visits = {Solution(three_tasks, operations(ROWS)): 1}
    visits[Solution(three_tasks, operations(ROWS))] += 1
    visits[Solution(three_tasks, operations(OTHER_ROWS))] = 1

    assert list(visits.values()) == [2, 1]


def test_hash_ignores_what_equality_ignores(three_tasks):
    solution = Solution(three_tasks, operations(ROWS))
    equal = Solution(three_tasks, operations(ROWS))
    equal.makespan += 1
    equal.machine_makespans[0] += 1

    assert solution == equal
    assert hash(solution) == hash(equal)


def test_operations_are_read_only(three_tasks):
    solution = Solution(three_tasks, operations(ROWS))

    with pytest.raises(ValueError, match='read-only'):
        solution.operation_2d_array[0, 3] = 1
    assert solution.operation_2d_array.tolist() == ROWS


def test_solution_does_not_change_with_the_array_it_was_made_from(three_tasks):
    rows = operations(ROWS)
    solution = Solution(three_tasks, rows)
    solutions = {solution}

    rows[0, 3] = 1

    assert solution.operation_2d_array.tolist() == ROWS
    assert solution in solutions
    assert solution == Solution(three_tasks, operations(ROWS))
    assert solution != Solution(three_tasks, rows)
    assert rows.flags.writeable, 'the array of the caller stays as it is'


def test_solution_does_not_change_with_a_read_only_view(three_tasks):
    rows = operations(ROWS)
    view = rows.view()
    view.flags.writeable = False
    solution = Solution(three_tasks, view)
    solutions = {solution}

    rows[0, 3] = 1

    assert solution.operation_2d_array.tolist() == ROWS
    assert solution in solutions


def test_operations_of_another_solution_are_not_copied(three_tasks):
    solution = Solution(three_tasks, operations(ROWS))

    assert Solution(three_tasks, solution.operation_2d_array).operation_2d_array is solution.operation_2d_array


def test_assigning_other_operations_changes_the_hash_with_them(three_tasks):
    solution = Solution(three_tasks, operations(ROWS))
    assert hash(solution) == hash(Solution(three_tasks, operations(ROWS)))
    rows = operations(OTHER_ROWS)

    solution.operation_2d_array = rows
    rows[0, 3] = 0

    assert solution.operation_2d_array.tolist() == OTHER_ROWS
    assert solution == Solution(three_tasks, operations(OTHER_ROWS))
    assert hash(solution) == hash(Solution(three_tasks, operations(OTHER_ROWS)))
    with pytest.raises(ValueError, match='read-only'):
        solution.operation_2d_array[0, 3] = 0


def test_assigned_operations_of_another_type_have_the_same_hash(three_tasks):
    solution = Solution(three_tasks, operations(ROWS))
    wide = Solution(three_tasks, operations(OTHER_ROWS))

    wide.operation_2d_array = np.array(ROWS, dtype=np.int64)

    assert wide == solution
    assert hash(wide) == hash(solution)
    assert wide == solution, 'the answer must not depend on whether the hashes are known'
    assert {solution, wide} == {solution}
    assert wide.operation_2d_array.dtype == np.intc
    with pytest.raises(TypeError, match='same_kind'):
        wide.operation_2d_array = np.array(ROWS, dtype=float)


@pytest.mark.parametrize(
    'duplicate',
    [lambda solution: pickle.loads(pickle.dumps(solution)), copy.copy, copy.deepcopy],
    ids=['pickle', 'copy', 'deepcopy'],
)
def test_copy_of_a_solution(three_tasks, duplicate):
    solution = Solution(three_tasks, operations(ROWS))
    hash(solution)  # a copy must not depend on whether the hash was computed already

    copied = duplicate(solution)

    assert copied == solution
    assert hash(copied) == hash(solution)
    assert copied in {solution}
    assert copied.makespan == solution.makespan
    with pytest.raises(ValueError, match='read-only'):
        copied.operation_2d_array[0, 3] = 1


def test_solution_is_not_equal_to_something_else(three_tasks):
    solution = Solution(three_tasks, operations(ROWS))

    assert solution != ROWS
    assert not solution == operations(ROWS).tobytes()
    assert solution not in {None, 9, 'solution'}
    assert None not in {solution}


def test_solution_of_a_subclass(three_tasks):
    class NamedSolution(Solution):
        name = 'plan A'

    solution = Solution(three_tasks, operations(ROWS))
    named = NamedSolution(three_tasks, operations(ROWS))

    assert named == solution
    assert solution == named
    assert {solution, named} == {solution}


def test_results_of_the_searches_can_be_put_in_a_set(three_tasks):
    factory = SolutionFactory(three_tasks, seed=1)
    population = factory.get_n_solutions(6)
    ga_agent = GeneticAlgorithmAgent(3, population, seed=1)
    ga_agent.start()
    ts_agent = TabuSearchAgent(5, False, population[0], neighborhood_size=3, neighborhood_wait=1, seed=1)
    ts_agent.start()

    solutions = {*ga_agent.result_population, ga_agent.best_solution, *ts_agent.all_solutions, ts_agent.best_solution}

    # the instance has two machines for one task and three orders that keep job 0 in sequence
    assert 1 <= len(solutions) <= 6
    for solution in solutions:
        assert not solution.operation_2d_array.flags.writeable
