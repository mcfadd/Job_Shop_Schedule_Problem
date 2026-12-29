"""
What a generation of the genetic algorithm does: every solution is a parent once, paired at random unless another
selection method is given, fitness proportionate selection prefers the better solutions, and a child competes with the
parent that it resembles (deterministic crowding).
"""

import inspect
import threading

import numpy as np
import pytest

from JSSP import FJSData, SolutionFactory, Solver
from JSSP._rng import Rng
from JSSP.genetic_algorithm import GASelectionEnum, GeneticAlgorithmAgent, ga
from JSSP.genetic_algorithm._ga_helpers import children_resemble_own_parents, crossover
from JSSP.genetic_algorithm.ga import _fitness_proportionate_selection, _tournament_selection
from JSSP.solution import Solution
from tests.util import fjs_data

MK01 = fjs_data / 'Brandimarte/Brandimarte_Mk01.fjs'

# No test may hang if a search does. Every search here takes less than a second.
TIME_LIMIT = 60


def with_time_limit(function):
    """
    Calls function in a thread and fails if it does not return in time. The thread is left behind in that case.
    """
    outcome = {}

    def run():
        try:
            outcome['result'] = function()
        except BaseException as e:
            outcome['exception'] = e

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(TIME_LIMIT)
    if not outcome:
        pytest.fail(f'did not return within {TIME_LIMIT} seconds')
    if 'exception' in outcome:
        raise outcome['exception']
    return outcome['result']


@pytest.fixture(scope='module')
def mk01():
    return FJSData(MK01)


class FixedRandom:
    """A random number generator that returns what the test tells it to."""

    def __init__(self, random):
        self._random = random

    def random(self):
        return self._random


def with_makespans(solutions, makespans):
    for solution, makespan in zip(solutions, makespans, strict=True):
        solution.makespan = makespan
    return solutions


# ---------------------------------------------------------------------------------------------------------------------
# selection
# ---------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    'random, selected',
    [
        # The fitness values are 90 for the makespan 10 and 10 for the makespan 90, the wheel stops at random * 100.
        pytest.param(0.0, 0, id='start'),
        pytest.param(0.5, 0, id='middle'),
        pytest.param(0.9, 0, id='end-of-the-better'),
        pytest.param(0.95, 1, id='worse'),
    ],
)
def test_fitness_proportionate_selection_prefers_the_shorter_makespan(mk01, random, selected):
    population = with_makespans(SolutionFactory(mk01, seed=1).get_n_solutions(2), [10.0, 90.0])
    expected = population[selected]

    parent = _fitness_proportionate_selection(population, rng=FixedRandom(random))

    assert parent is expected
    assert len(population) == 1 and population[0] is not expected


def test_fitness_proportionate_selection_of_equally_good_solutions(mk01):
    solutions = with_makespans(SolutionFactory(mk01, seed=1).get_n_solutions(4), [25.0] * 4)

    for random, selected in ((0.1, 0), (0.3, 1), (0.6, 2), (0.9, 3)):
        population = solutions[:]
        assert _fitness_proportionate_selection(population, rng=FixedRandom(random)) is solutions[selected]


def test_fitness_proportionate_selection_takes_the_last_solution_that_is_left(mk01):
    population = SolutionFactory(mk01, seed=1).get_n_solutions(1)
    only = population[0]

    assert _fitness_proportionate_selection(population, rng=FixedRandom(0.999)) is only
    assert population == []


@pytest.mark.parametrize('size', [1, 2, 3])
def test_tournament_with_fewer_solutions_than_its_size(mk01, size):
    population = with_makespans(SolutionFactory(mk01, seed=1).get_n_solutions(size), [30.0, 20.0, 40.0][:size])
    best = min(population, key=lambda solution: solution.makespan)

    # all of them are in the tournament, so the random numbers do not matter
    assert _tournament_selection(population, 5) is best
    assert len(population) == size - 1


@pytest.mark.parametrize(
    'function',
    [GeneticAlgorithmAgent, Solver.genetic_algorithm_time, Solver.genetic_algorithm_iter],
    ids=lambda function: function.__name__,
)
def test_parents_are_paired_at_random_by_default(function):
    assert inspect.signature(function).parameters['selection_method_enum'].default is GASelectionEnum.RANDOM


def test_search_without_a_selection_method_is_one_with_random_selection(mk01):
    population = SolutionFactory(mk01, seed=2).get_n_solutions(20)

    def result(**parameters):
        agent = GeneticAlgorithmAgent(3, population, seed=3, **parameters)
        with_time_limit(agent.start)
        return agent.result_population

    assert result() == result(selection_method_enum=GASelectionEnum.RANDOM)
    assert result() != result(selection_method_enum=GASelectionEnum.TOURNAMENT)


@pytest.mark.parametrize('selection_method', list(GASelectionEnum), ids=lambda member: member.name)
@pytest.mark.parametrize('population_size, pairs', [(20, 10), (21, 10), (6, 3), (2, 1)])
def test_every_solution_is_a_parent_once_per_generation(mk01, monkeypatch, selection_method, population_size, pairs):
    """selection_size solutions used to be left over, for a tournament they were the worst and never bred."""
    population = SolutionFactory(mk01, seed=2).get_n_solutions(population_size)
    parents = []
    real_crossover = ga.crossover

    def crossover(parent1, *arguments):
        parents.append(parent1)
        return real_crossover(parent1, *arguments)

    monkeypatch.setattr(ga, 'crossover', crossover)
    calls = []
    agent = GeneticAlgorithmAgent(1, population, selection_method_enum=selection_method, selection_size=5, seed=3)
    with_time_limit(lambda: agent.start(callback=lambda: calls.append(None)))

    assert len(calls) == pairs
    assert len({id(parent) for parent in parents}) == 2 * pairs
    assert all(any(parent is solution for solution in population) for parent in parents)
    assert len(agent.result_population) == population_size


@pytest.mark.parametrize(
    'population_size, expected_sizes', [(12, [12, 11, 10, 9, 8, 7, 6, 5]), (11, [11, 10, 9, 8, 7, 6, 5, 4])]
)
def test_callable_of_the_user_is_called_with_at_least_selection_size_solutions(mk01, population_size, expected_sizes):
    population = SolutionFactory(mk01, seed=2).get_n_solutions(population_size)
    sizes = []

    def first(population, selection_size):
        sizes.append(len(population))
        return population.pop(0)

    agent = GeneticAlgorithmAgent(1, population, selection_method_enum=first, selection_size=4, seed=3)
    with_time_limit(agent.start)

    # a pair is taken while more than selection_size solutions are there
    assert sizes == expected_sizes
    # the others go on as they are
    left_over = population[len(expected_sizes) :]
    assert all(
        left is original
        for left, original in zip(agent.result_population[len(expected_sizes) :], left_over, strict=True)
    )


# ---------------------------------------------------------------------------------------------------------------------
# which child resembles which parent
# ---------------------------------------------------------------------------------------------------------------------

# job 0: task 0 on machine 0 or 1, then task 1 on machine 0 or 1. job 1: task 0 on machine 0 or 1.
THREE_TASKS = '2 2\n2 2 1 3 2 5 2 1 2 2 2\n1 2 1 4 2 4\n'


@pytest.fixture
def three_tasks(tmp_path):
    file = tmp_path / 'three_tasks.fjs'
    file.write_text(THREE_TASKS)
    return FJSData(file)


def solution(data, rows):
    return Solution(data, np.array(rows, dtype=np.intc))


def differences(solution, other_solution):
    """The tasks that two solutions have on different machines plus the places where their lists of operations differ."""
    rows, other_rows = solution.operation_2d_array.tolist(), other_solution.operation_2d_array.tolist()
    machines = {(job_id, task_id): machine for job_id, task_id, _, machine in rows}
    return sum(machines[job_id, task_id] != machine for job_id, task_id, _, machine in other_rows) + sum(
        row[:2] != other_row[:2] for row, other_row in zip(rows, other_rows, strict=True)
    )


def test_differences_between_small_solutions(three_tasks):
    """What the helper of these tests counts, which the compiled code is compared with below."""
    first = solution(three_tasks, [[0, 0, 0, 0], [0, 1, 1, 0], [1, 0, 0, 0]])

    for other_rows, expected in (
        ([[0, 0, 0, 0], [0, 1, 1, 0], [1, 0, 0, 0]], 0),
        ([[0, 0, 0, 1], [0, 1, 1, 0], [1, 0, 0, 0]], 1),
        ([[0, 0, 0, 1], [0, 1, 1, 1], [1, 0, 0, 1]], 3),
        ([[0, 0, 0, 0], [1, 0, 0, 0], [0, 1, 1, 0]], 2),
        ([[1, 0, 0, 0], [0, 0, 0, 0], [0, 1, 1, 0]], 3),
        ([[1, 0, 0, 1], [0, 0, 0, 1], [0, 1, 1, 1]], 6),
    ):
        other = solution(three_tasks, other_rows)
        assert differences(first, other) == differences(other, first) == expected


@pytest.mark.parametrize('mutation_probability', [0.0, 1.0])
def test_children_are_matched_so_that_the_fewest_machines_and_places_differ(mk01, mutation_probability):
    index = mk01.job_task_index_matrix
    population = SolutionFactory(mk01, seed=6).get_n_solutions(40)
    rng = Rng(7)
    answers = set()

    for parent1, parent2 in zip(population, population[1:], strict=False):
        child1 = crossover(parent1, parent2, mutation_probability, index, rng)
        child2 = crossover(parent2, parent1, mutation_probability, index, rng)
        own = differences(parent1, child1) + differences(parent2, child2)
        other = differences(parent1, child2) + differences(parent2, child1)

        assert children_resemble_own_parents(parent1, parent2, child1, child2, index) == (own <= other)
        assert children_resemble_own_parents(parent1, parent2, child2, child1, index) == (other <= own)
        answers.add(own <= other)

    # both answers occur, so the comparison above is not one with a constant
    assert answers == {True, False}


def test_solutions_of_two_instances_are_not_compared(three_tasks, mk01):
    small = solution(three_tasks, [[0, 0, 0, 0], [0, 1, 1, 0], [1, 0, 0, 0]])
    large = SolutionFactory(mk01, seed=1).get_solution()

    with pytest.raises(ValueError, match='not of the same instance'):
        children_resemble_own_parents(large, large, large, small, mk01.job_task_index_matrix)


def test_children_are_matched_with_the_parents_they_resemble(three_tasks):
    index = three_tasks.job_task_index_matrix
    parent1 = solution(three_tasks, [[0, 0, 0, 0], [0, 1, 1, 0], [1, 0, 0, 0]])
    parent2 = solution(three_tasks, [[1, 0, 0, 1], [0, 0, 0, 1], [0, 1, 1, 1]])
    like_parent1 = solution(three_tasks, [[0, 0, 0, 0], [0, 1, 1, 1], [1, 0, 0, 0]])
    like_parent2 = solution(three_tasks, [[1, 0, 0, 1], [0, 0, 0, 0], [0, 1, 1, 1]])

    assert children_resemble_own_parents(parent1, parent2, like_parent1, like_parent2, index)
    assert not children_resemble_own_parents(parent1, parent2, like_parent2, like_parent1, index)
    assert not children_resemble_own_parents(parent2, parent1, like_parent1, like_parent2, index)
    # no difference either way: each child stays with the parent that gave it its block of operations
    assert children_resemble_own_parents(parent1, parent2, like_parent1, like_parent1, index)
    assert children_resemble_own_parents(parent1, parent1, like_parent1, like_parent2, index)


# ---------------------------------------------------------------------------------------------------------------------
# replacement
# ---------------------------------------------------------------------------------------------------------------------


def change_machine(data, parent, makespan):
    """A solution that differs from parent in the machine of one operation, with a makespan that the test chooses."""
    operations = parent.operation_2d_array.copy()
    for row, (job_id, task_id, _, machine) in enumerate(operations.tolist()):
        others = [usable for usable in data.get_job(job_id).get_task(task_id).usable_machines if usable != machine]
        if others:
            operations[row, 3] = others[0]
            break
    child = Solution(data, operations)
    child.makespan = makespan
    return child


def one_generation(mk01, monkeypatch, parent_makespans, child_makespans, children_of=(0, 1), machines=None):
    """
    Runs one generation with two parents whose children are given: child i is a copy of parent children_of[i] with one
    other machine, and comes from the crossover that takes its block from parent i. With machines='same' a child also
    has the machine makespans of the parent it resembles, with machines='later' one of them is longer, but not the
    longest. Returns the parents, the children and what is in their places in the next generation.
    """
    parents = with_makespans(SolutionFactory(mk01, seed=4).get_n_solutions(2), parent_makespans)
    children = [
        change_machine(mk01, parents[resembles], makespan)
        for resembles, makespan in zip(children_of, child_makespans, strict=True)
    ]
    if machines is not None:
        for child, resembles in zip(children, children_of, strict=True):
            child.machine_makespans = np.array(parents[resembles].machine_makespans)
            if machines == 'later':
                child.machine_makespans[int(np.argmin(child.machine_makespans))] += 0.5
    assert differences(parents[0], parents[1]) > 10
    spare = SolutionFactory(mk01, seed=5).get_solution()

    def crossover(parent1, *_):
        return children[0] if parent1 is parents[0] else children[1]

    def in_order(population, selection_size):
        return population.pop(0)

    monkeypatch.setattr(ga, 'crossover', crossover)
    # A callable is called while more than selection_size solutions are left: for the two parents, not for the spare.
    agent = GeneticAlgorithmAgent(1, [*parents, spare], selection_method_enum=in_order, selection_size=2, seed=5)
    with_time_limit(agent.start)

    assert len(agent.result_population) == 3 and agent.result_population[2] is spare
    return parents, children, agent.result_population[:2]


def identities(solutions):
    return sorted(id(solution) for solution in solutions)


def test_better_child_takes_the_place_of_its_parent(mk01, monkeypatch):
    parents, children, result = one_generation(mk01, monkeypatch, [50.0, 60.0], [45.0, 70.0])

    assert identities(result) == identities([children[0], parents[1]])


def test_child_that_is_as_good_as_its_parent_takes_its_place(mk01, monkeypatch):
    """So the search can move on among solutions with the same makespan, where the parents used to stay."""
    parents, children, result = one_generation(mk01, monkeypatch, [50.0, 60.0], [50.0, 60.0], machines='same')

    assert not parents[0] < children[0] and not children[0] < parents[0]
    assert identities(result) == identities(children)


def test_child_with_the_same_makespan_and_a_machine_that_is_busy_longer_loses(mk01, monkeypatch):
    """Solutions with the same makespan are ordered by the makespans of the other machines."""
    parents, children, result = one_generation(mk01, monkeypatch, [50.0, 60.0], [50.0, 60.0], machines='later')

    assert parents[0] < children[0] and parents[1] < children[1]
    assert identities(result) == identities(parents)


def test_child_does_not_take_the_place_of_the_other_parent(mk01, monkeypatch):
    """
    Both children are worse than the parent they resemble and better than the other parent. The best two of the four
    used to go on, which were parent 0 and its child: the other parent and everything in it was lost.
    """
    parents, children, result = one_generation(mk01, monkeypatch, [50.0, 90.0], [60.0, 95.0])

    assert identities(result) == identities(parents)


def test_children_compete_with_the_parents_they_resemble_whatever_their_order(mk01, monkeypatch):
    """Child 0 resembles parent 1 and child 1 resembles parent 0."""
    parents, children, result = one_generation(mk01, monkeypatch, [50.0, 90.0], [80.0, 60.0], children_of=(1, 0))

    # child 0 (80) beats parent 1 (90), child 1 (60) loses against parent 0 (50)
    assert identities(result) == identities([parents[0], children[0]])


def test_two_good_children_take_the_places_of_both_parents(mk01, monkeypatch):
    parents, children, result = one_generation(mk01, monkeypatch, [50.0, 90.0], [40.0, 45.0])

    assert identities(result) == identities(children)


@pytest.mark.parametrize('loser_goes_on_already', [False, True])
def test_winner_that_is_in_the_next_generation_already_is_not_added_again(mk01, monkeypatch, loser_goes_on_already):
    """
    The first two parents and the next two have the same good child. For the second pair the parent that lost against it
    goes on in its place, or a random solution if a solution equal to that parent goes on already.
    """
    a, b, c, d, spare = with_makespans(SolutionFactory(mk01, seed=4).get_n_solutions(5), [50.0, 60.0, 70.0, 80.0, 90.0])
    if loser_goes_on_already:
        c = Solution(mk01, b.operation_2d_array.copy())
        c.makespan = b.makespan
    best = change_machine(mk01, a, 40.0)
    same = change_machine(mk01, a, 40.0)
    children = {id(a): best, id(b): change_machine(mk01, b, 65.0), id(c): same, id(d): change_machine(mk01, d, 85.0)}
    # the child that is good competes with the first parent of its pair, not with the second one
    index = mk01.job_task_index_matrix
    assert children_resemble_own_parents(a, b, children[id(a)], children[id(b)], index)
    assert children_resemble_own_parents(c, d, children[id(c)], children[id(d)], index)

    def in_order(population, selection_size):
        return population.pop(0)

    monkeypatch.setattr(ga, 'crossover', lambda parent1, *_: children[id(parent1)])
    agent = GeneticAlgorithmAgent(1, [a, b, c, d, spare], selection_method_enum=in_order, selection_size=2, seed=5)
    with_time_limit(agent.start)

    first, second, third, fourth, fifth = agent.result_population
    assert first is best and second is b and fourth is d and fifth is spare
    if loser_goes_on_already:
        assert third not in [a, b, c, d, spare, *children.values()]
    else:
        assert third is c


@pytest.mark.parametrize('selection_method', list(GASelectionEnum), ids=lambda member: member.name)
@pytest.mark.parametrize('seed', [1, 2, 3])
def test_population_keeps_its_best_solution_and_has_no_solution_twice(mk01, selection_method, seed):
    population = SolutionFactory(mk01, seed=seed).get_n_solutions(30)
    initial_best = min(solution.makespan for solution in population)

    agent = GeneticAlgorithmAgent(15, population, selection_method_enum=selection_method, selection_size=4, seed=seed)
    with_time_limit(agent.start)

    result = agent.result_population
    assert len(result) == 30
    assert len(set(result)) == 30
    assert min(solution.makespan for solution in result) == agent.best_solution.makespan <= initial_best
