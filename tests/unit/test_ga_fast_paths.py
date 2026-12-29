"""
The genetic algorithm takes shortcuts for speed: the crossover builds its child without the constructor of Solution,
duplicates are looked up in a set, and solutions are compared by their bytes. None of them may change a result.
"""

import numpy as np
import pytest

from JSSP import FJSData, SolutionFactory, SpreadsheetData
from JSSP._rng import Rng
from JSSP.exception import InfeasibleSolutionException
from JSSP.genetic_algorithm import GASelectionEnum, GeneticAlgorithmAgent
from JSSP.genetic_algorithm._ga_helpers import _check_placement, crossover
from JSSP.genetic_algorithm.ga import _fitness_proportionate_selection, _tournament_selection
from JSSP.solution import Solution
from JSSP.solution._makespan import compute_machine_makespans, compute_machine_makespans_and_makespan
from tests.conftest import CSV_FILES
from tests.util import fjs_data

# job 0: task 0 on machine 0 (3 minutes) or machine 1 (5 minutes), then task 1 on machine 1 (2 minutes)
# job 1: task 0 on machine 1 (4 minutes)
THREE_TASKS = '2 2\n2 2 1 3 2 5 1 2 2\n1 1 2 4\n'

INSTANCES = ['Brandimarte_Mk01', 'Hurink_edata_la01', 'setup times', 'three tasks']


@pytest.fixture(params=INSTANCES)
def instance(request, tmp_path):
    if request.param == 'setup times':
        return SpreadsheetData(*CSV_FILES)
    if request.param == 'three tasks':
        file = tmp_path / 'three_tasks.fjs'
        file.write_text(THREE_TASKS)
        return FJSData(file)
    return FJSData(next(fjs_data.rglob(f'{request.param}.fjs')))


def crossover_step_by_step(parent1, parent2, mutation_probability, data, rng):
    """
    The crossover as it was written before it built the child in one pass: every operation of parent2 is placed with
    _check_placement, and the child goes through the constructor of Solution. Then the two mutations, with lists in
    place of the loops of the compiled code. It draws the same random numbers.
    """
    p1 = np.array(parent1.operation_2d_array)
    p2 = np.array(parent2.operation_2d_array)
    block_start = rng.below(p1.shape[0] - 1)
    block_end = block_start + rng.below(p1.shape[0] - block_start)
    block = np.ascontiguousarray(p1[block_start:block_end])

    top, bottom = [], []
    for operation in p2:
        placement = _check_placement(operation, block)
        if placement < 0:
            top.append(operation)
        elif placement > 0:
            bottom.append(operation)
    child = np.array([*top, *block, *bottom], dtype=np.intc)

    if rng.random() < mutation_probability:
        row = rng.below(child.shape[0])
        processing_times = data.task_processing_times_matrix[data.job_task_index_matrix[child[row, 0], child[row, 1]]]
        usable_machines = [machine for machine, time in enumerate(processing_times) if time >= 0]
        child[row, 3] = usable_machines[rng.below(len(usable_machines))]

    if rng.random() < mutation_probability:
        row = rng.below(child.shape[0])
        job_id, _, sequence, _ = operation = child[row].tolist()
        rows = child.tolist()
        lower = max((i for i in range(row) if rows[i][0] == job_id and rows[i][2] < sequence), default=-1)
        upper = min(
            (i for i in range(row + 1, len(rows)) if rows[i][0] == job_id and rows[i][2] > sequence), default=len(rows)
        )
        places = [place for place in range(lower + 1, upper) if place != row]
        if places:
            del rows[row]
            rows.insert(places[rng.below(len(places))], operation)
            child = np.array(rows, dtype=np.intc)

    return Solution(data, child)


def outcome(make_child):
    """What a crossover gives: everything that there is to a child, or that the child is infeasible."""
    try:
        child = make_child()
    except InfeasibleSolutionException:
        return 'infeasible'
    return (
        child.operation_2d_array.tolist(),
        float(child.makespan).hex(),
        [float(makespan).hex() for makespan in child.machine_makespans],
    )


@pytest.mark.parametrize('mutation_probability', [0.0, 0.5, 1.0])
def test_crossover_agrees_with_placing_the_operations_one_by_one(instance, mutation_probability):
    population = SolutionFactory(instance, seed=1).get_n_solutions(12)
    matrices = instance.job_task_index_matrix, instance.usable_machines_matrix
    rng, reference_rng = Rng(7), Rng(7)

    for parent1 in population:
        for parent2 in population:
            child = outcome(lambda: crossover(parent1, parent2, mutation_probability, *matrices, rng))  # noqa: B023
            expected = outcome(
                lambda: crossover_step_by_step(parent1, parent2, mutation_probability, instance, reference_rng)  # noqa: B023
            )

            assert child == expected
            # both have drawn the same numbers, also for a child that turned out to be infeasible
            assert rng.bit_generator.state == reference_rng.bit_generator.state


def test_child_is_what_the_constructor_of_solution_makes(instance):
    population = SolutionFactory(instance, seed=2).get_n_solutions(10)
    matrices = instance.job_task_index_matrix, instance.usable_machines_matrix
    rng = Rng(3)
    children = []
    for parent1, parent2 in zip(population, population[1:], strict=False):
        try:
            children.append(crossover(parent1, parent2, 0.8, *matrices, rng))
        except InfeasibleSolutionException:
            pass
    assert children, 'every child was infeasible, the test needs other parents'

    for child in children:
        same = Solution(instance, child.operation_2d_array.copy())

        assert type(child) is Solution
        assert child == same
        assert hash(child) == hash(same)
        assert type(child.makespan) is float
        assert child.makespan == same.makespan
        assert list(child.machine_makespans) == list(same.machine_makespans)
        assert child.data is instance
        assert child.operation_2d_array.dtype == np.intc
        assert child.operation_2d_array.flags.c_contiguous
        assert not child.operation_2d_array.flags.writeable
        assert not child < same and not child > same
        # a memory view like that of the constructor, which also takes item assignment
        assert not isinstance(child.machine_makespans, np.ndarray)
        child.machine_makespans[0] += 1
        assert child.machine_makespans[0] == same.machine_makespans[0] + 1


def test_crossover_leaves_its_parents_alone(instance):
    parent1, parent2 = SolutionFactory(instance, seed=4).get_n_solutions(2)
    before = parent1.operation_2d_array.tolist(), parent2.operation_2d_array.tolist()
    rng = Rng(5)

    for _ in range(30):
        try:
            child = crossover(
                parent1, parent2, 1.0, instance.job_task_index_matrix, instance.usable_machines_matrix, rng
            )
        except InfeasibleSolutionException:
            continue
        assert child.operation_2d_array is not parent1.operation_2d_array
        assert child.operation_2d_array is not parent2.operation_2d_array

    assert (parent1.operation_2d_array.tolist(), parent2.operation_2d_array.tolist()) == before


def test_crossover_of_solutions_of_two_instances(tmp_path):
    file = tmp_path / 'three_tasks.fjs'
    file.write_text(THREE_TASKS)
    small = FJSData(file)
    mk01 = FJSData(fjs_data / 'Brandimarte/Brandimarte_Mk01.fjs')
    parent1 = SolutionFactory(small, seed=1).get_solution()
    parent2 = SolutionFactory(mk01, seed=1).get_solution()

    for parents in ((parent1, parent2), (parent2, parent1)):
        with pytest.raises(ValueError, match='two solutions of the same instance'):
            crossover(*parents, 0.8, mk01.job_task_index_matrix, mk01.usable_machines_matrix, Rng(1))


def test_crossover_of_solutions_of_two_instances_with_as_many_operations(tmp_path):
    """The tasks of one instance are outside of the matrices of the other. That ended the interpreter."""
    files = tmp_path / 'two_jobs.fjs', tmp_path / 'six_jobs.fjs'
    files[0].write_text('2 2\n' + '3 2 1 3 2 5 2 1 3 2 5 2 1 3 2 5\n' * 2)
    files[1].write_text('6 2\n' + '1 2 1 3 2 5\n' * 6)
    two_jobs, six_jobs = map(FJSData, files)
    parent1 = SolutionFactory(two_jobs, seed=1).get_solution()
    parent2 = SolutionFactory(six_jobs, seed=1).get_solution()
    assert parent1.operation_2d_array.shape == parent2.operation_2d_array.shape

    for parents, data in (((parent1, parent2), two_jobs), ((parent2, parent1), six_jobs)):
        for seed in range(20):
            with pytest.raises(ValueError, match='two solutions of the same instance'):
                crossover(*parents, 0.8, data.job_task_index_matrix, data.usable_machines_matrix, Rng(seed))

    with pytest.raises(ValueError, match='two solutions of the same instance'):
        GeneticAlgorithmAgent(1, [parent1, parent2, parent1, parent2], selection_size=2, seed=1).start()


def test_crossover_with_a_parent_that_has_a_task_twice(tmp_path):
    """Solution does not check operations that are assigned. The child had more operations than its array has rows."""
    file = tmp_path / 'three_tasks.fjs'
    file.write_text(THREE_TASKS)
    data = FJSData(file)
    parent, broken = SolutionFactory(data, seed=1).get_n_solutions(2)
    broken.operation_2d_array = np.array([[0, 0, 0, 0]] * 3, dtype=np.intc)

    for seed in range(20):
        # the crossover draws the start and then the length of the block
        rng = Rng(seed)
        block_is_empty = rng.below(3 - rng.below(2)) == 0
        # an empty block has nothing to compare, the makespan evaluation finds the second [0, 0, 0, 0] then
        with pytest.raises(InfeasibleSolutionException if block_is_empty else ValueError):
            crossover(parent, broken, 0.0, data.job_task_index_matrix, data.usable_machines_matrix, Rng(seed))


def test_makespan_comes_with_the_machine_makespans(instance):
    matrices = (
        instance.task_processing_times_matrix,
        instance.sequence_dependency_matrix,
        instance.job_task_index_matrix,
    )
    for solution in SolutionFactory(instance, seed=6).get_n_solutions(10):
        machine_makespans, makespan = compute_machine_makespans_and_makespan(solution.operation_2d_array, *matrices)

        assert list(machine_makespans) == list(compute_machine_makespans(solution.operation_2d_array, *matrices))
        assert type(makespan) is float
        assert makespan == max(machine_makespans)
        assert makespan == solution.makespan


def test_solutions_with_arrays_of_another_type_are_compared_by_value(tmp_path):
    file = tmp_path / 'three_tasks.fjs'
    file.write_text(THREE_TASKS)
    data = FJSData(file)
    rows = [[0, 0, 0, 0], [0, 1, 1, 1], [1, 0, 0, 1]]
    solution = Solution(data, np.array(rows, dtype=np.intc))
    wide = Solution(data, np.array(rows, dtype=np.intc))
    wide.operation_2d_array = np.array(rows, dtype=np.int64)
    other = Solution(data, np.array(rows, dtype=np.intc))
    other.operation_2d_array = np.array([rows[2], rows[0], rows[1]], dtype=np.int64)

    assert solution == wide
    assert wide == solution
    assert solution != other
    assert wide != other


def test_equal_solutions_are_equal_whether_they_were_hashed_or_not(tmp_path):
    file = tmp_path / 'three_tasks.fjs'
    file.write_text(THREE_TASKS)
    data = FJSData(file)
    rows = [[0, 0, 0, 0], [0, 1, 1, 1], [1, 0, 0, 1]]
    other_rows = [[0, 0, 0, 1], [0, 1, 1, 1], [1, 0, 0, 1]]

    for hash_first in ((), (0,), (1,), (0, 1)):
        solutions = [Solution(data, np.array(rows, dtype=np.intc)) for _ in range(2)]
        other = Solution(data, np.array(other_rows, dtype=np.intc))
        for index in hash_first:
            hash(solutions[index])
            hash(other)

        assert solutions[0] == solutions[1]
        assert solutions[0] != other
        assert other != solutions[1]


class CountsComparisons(Solution):
    comparisons = 0

    def __eq__(self, other):
        CountsComparisons.comparisons += 1
        return super().__eq__(other)

    __hash__ = Solution.__hash__


def test_generation_does_not_compare_every_solution_with_every_other():
    data = FJSData(fjs_data / 'Brandimarte/Brandimarte_Mk01.fjs')
    population_size, generations = 60, 4
    population = [
        CountsComparisons(data, solution.operation_2d_array)
        for solution in SolutionFactory(data, seed=1).get_n_solutions(population_size)
    ]
    CountsComparisons.comparisons = 0
    agent = GeneticAlgorithmAgent(generations, population, selection_method_enum=GASelectionEnum.RANDOM, seed=1)
    agent.start(callback=lambda: None)

    # Only comparisons with a solution of the initial population are counted, the children are of the class Solution.
    # What is left are the two comparisons of a child with its parents. Looking every solution up in the list of the
    # next generation took 3311 comparisons here.
    assert CountsComparisons.comparisons <= 2 * population_size * generations
    assert len(agent.result_population) == population_size


class FixedSample:
    """A random number generator that draws what the test tells it to."""

    def __init__(self, sample=None, random=None):
        self._sample = sample
        self._random = random

    def sample(self, n, k):
        assert len(self._sample) == k and max(self._sample) < n
        return list(self._sample)

    def random(self):
        return self._random


def test_tournament_takes_the_first_drawn_of_the_best(csv_data_solution_factory):
    population = csv_data_solution_factory.get_n_solutions(6)
    for solution, makespan in zip(population, [50, 30, 40, 30, 30, 60], strict=True):
        solution.makespan = makespan
    expected = population[3]

    parent = _tournament_selection(population, 4, FixedSample(sample=[0, 3, 1, 4]))

    assert parent is expected
    assert len(population) == 5 and all(solution is not expected for solution in population)


def test_fitness_proportionate_selection_removes_the_first_equal_solution(csv_data, csv_data_solution_factory):
    population = csv_data_solution_factory.get_n_solutions(4)
    twin = Solution(csv_data, population[2].operation_2d_array)
    population.insert(1, twin)
    for solution in population:
        solution.makespan = 10.0
    chosen = population[3]
    others = [population[0], population[2], population[3], population[4]]

    # the partial sums are 10, 20, 30, 40, 50: 0.7 of the sum is reached at the fourth solution
    parent = _fitness_proportionate_selection(population, rng=FixedSample(random=0.7))

    assert parent is chosen
    assert len(population) == 4
    assert all(left is expected for left, expected in zip(population, others, strict=True))
