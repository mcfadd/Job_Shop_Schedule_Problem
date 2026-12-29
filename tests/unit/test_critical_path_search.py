"""
The core of the tabu search, CriticalPathSearch: its neighborhood against brute force, its makespans against Solution,
and what it keeps of a search.

The assertions hold for every solution, so they do not depend on where a search happens to be.
"""

import numpy as np
import pytest

from JSSP import FJSData, SolutionFactory, SpreadsheetData
from JSSP._rng import Rng
from JSSP.exception import InfeasibleSolutionException
from JSSP.solution import Solution
from JSSP.solution._makespan import compute_machine_makespans
from JSSP.tabu_search._critical_path import CriticalPathSearch
from tests.made_up_instances import write_instance, write_random_instance
from tests.util import fjs_data


@pytest.fixture(scope='module')
def mk01():
    return FJSData(fjs_data / 'Brandimarte' / 'Brandimarte_Mk01.fjs')


@pytest.fixture(scope='module')
def forbidden_pairs_data(tmp_path_factory):
    """Setup times, shared sequence numbers and forbidden pairs, also between tasks of different jobs."""
    return SpreadsheetData(*write_random_instance(tmp_path_factory.mktemp('forbidden_pairs'), seed=20261229))


def make_search(data, seed=1, num_solutions=1, tabu_list_size=20, neighborhood_size=200, count_tabu_moves=False):
    initial_solution = SolutionFactory(data, seed=seed).get_solution()
    search = CriticalPathSearch(
        data,
        initial_solution.operation_2d_array,
        Rng(seed),
        num_solutions,
        tabu_list_size,
        neighborhood_size,
        0.8,
        100,
        count_tabu_moves=count_tabu_moves,
    )
    return search, initial_solution


def get_rows(data):
    """[job, task, sequence] of every operation, by its index"""
    operations = SolutionFactory(data, seed=1).get_solution().operation_2d_array.tolist()
    rows = {data.job_task_index_matrix[job, task]: [job, task, sequence] for job, task, sequence, _ in operations}
    return [rows[index] for index in range(len(rows))]


def build_operation_list(rows, machine_sequences):
    """
    Puts the operations of machine sequences into an order that Solution accepts: an operation is next if it is the
    first of its machine that is left, and no operation of its job with a lower sequence number is left.

    :returns: operation list, or None if the operations wait for each other in a circle
    """
    queues = [list(sequence) for sequence in machine_sequences]
    left = {}  # (job, sequence) -> number of operations that are not in the list yet
    for job, _, sequence in rows:
        left[job, sequence] = left.get((job, sequence), 0) + 1
    operations = []
    while len(operations) < len(rows):
        for machine, queue in enumerate(queues):
            if queue:
                job, task, sequence = rows[queue[0]]
                if not any(left[key] for key in left if key[0] == job and key[1] < sequence):
                    operations.append([job, task, sequence, machine])
                    left[job, sequence] -= 1
                    del queue[0]
                    break
        else:
            return None
    return np.array(operations, dtype=np.intc)


def brute_force_insertions(data, rows, machine_sequences, op):
    """
    Tries every position of an operation on every machine that it can use by building the schedule.

    :returns: {(machine, operation after which it goes or -1): makespan} of the feasible ones but the current one
    """
    current_machine = next(machine for machine, sequence in enumerate(machine_sequences) if op in sequence)
    position = machine_sequences[current_machine].index(op)
    current = current_machine, machine_sequences[current_machine][position - 1] if position > 0 else -1
    feasible = {}
    for machine in np.flatnonzero(data.task_processing_times_matrix[op] >= 0):
        others = [other for other in machine_sequences[machine] if other != op]
        for position in range(len(others) + 1):
            after = others[position - 1] if position > 0 else -1
            if (machine, after) == current:
                continue
            sequences = [[other for other in sequence if other != op] for sequence in machine_sequences]
            sequences[machine].insert(position, op)
            operations = build_operation_list(rows, sequences)
            if operations is None:
                continue
            try:
                feasible[int(machine), after] = Solution(data, operations).makespan
            except InfeasibleSolutionException:
                pass
    return feasible


def check_neighborhood(data, search, operations):
    """
    :returns: number of insertions that were compared, and of operations that cannot be taken out
    """
    rows, machine_sequences = get_rows(data), search.machine_sequences()
    has_setup_times = bool(np.any(data.sequence_dependency_matrix))
    compared = stuck = exact = 0
    for op in operations:
        expected = brute_force_insertions(data, rows, machine_sequences, op)
        listed = search.insertions_of(op)
        if listed is None:
            # its machine neighbors must not follow each other, and they would wherever else it went
            assert expected == {}
            stuck += 1
            continue
        assert set(listed) == set(expected), f'operation {op}'
        if not has_setup_times:
            # the estimate is the makespan after the move
            for position, (_, bound) in listed.items():
                assert bound == pytest.approx(expected[position], rel=1e-9), f'operation {op} to {position}'
        compared += len(listed)
        exact += sum(bound == pytest.approx(expected[position], rel=1e-9) for position, (_, bound) in listed.items())
    # With setup times the estimate is not always the makespan. On these instances it is for 98% of the insertions or
    # more, and for less than 80% if one of the two setup times of the operation that moves is left out.
    assert exact > 0.95 * compared
    return compared, stuck


@pytest.mark.parametrize('iterations_before', [0, 60])
def test_insertions_match_brute_force_without_setup_times(mk01, iterations_before):
    search, _ = make_search(mk01)
    search.run(iterations_before)

    compared, _ = check_neighborhood(mk01, search, range(search.n))

    assert compared > 300


@pytest.mark.parametrize('iterations_before', [0, 60])
def test_insertions_match_brute_force_with_setup_times_and_shared_sequence_numbers(csv_data, iterations_before):
    search, _ = make_search(csv_data)
    search.run(iterations_before)

    compared, _ = check_neighborhood(csv_data, search, range(0, search.n, 19))

    assert compared > 300


@pytest.mark.parametrize('iterations_before', [0, 60])
def test_insertions_match_brute_force_with_forbidden_pairs_between_jobs(forbidden_pairs_data, iterations_before):
    search, _ = make_search(forbidden_pairs_data)
    search.run(iterations_before)

    compared, stuck = check_neighborhood(forbidden_pairs_data, search, range(search.n))

    assert compared > 300
    if iterations_before == 0:
        # the instance and the initial solution are fixed, so this says that the case is covered
        assert stuck > 0


@pytest.mark.parametrize('data_name', ['mk01', 'csv_data', 'forbidden_pairs_data'])
def test_makespan_of_every_move_is_the_one_of_the_solution(data_name, request):
    """The search and compute_machine_makespans add in the same order: the same double, not only nearly."""
    data = request.getfixturevalue(data_name)
    search, initial_solution = make_search(data)
    assert search.makespan == initial_solution.makespan

    makespans = set()
    for _ in range(150):
        search.run(1)
        # Solution raises if the operation list is infeasible or incomplete
        assert Solution(data, search.operations()).makespan == search.makespan
        makespans.add(search.makespan)

    assert len(makespans) > 10
    assert search.best_makespan == min(makespans) < initial_solution.makespan


@pytest.mark.parametrize('calls', [[300], [1] * 300, [7, 0, 193, 1, 99]], ids=['one call', 'by one', 'uneven'])
def test_result_does_not_depend_on_how_run_is_called(csv_data, calls):
    expected, _ = make_search(csv_data, num_solutions=3)
    expected.run(300)

    search, _ = make_search(csv_data, num_solutions=3)
    for iterations in calls:
        search.run(iterations)
        search.solutions()  # asking in between changes nothing

    assert search.iterations == 300
    np.testing.assert_array_equal(search.operations(), expected.operations())
    assert [makespan for makespan, _, _ in search.solutions()] == [makespan for makespan, _, _ in expected.solutions()]
    for (_, operations, _), (_, expected_operations, _) in zip(search.solutions(), expected.solutions(), strict=True):
        np.testing.assert_array_equal(operations, expected_operations)


def test_solutions_are_the_best_different_ones(csv_data):
    search, initial_solution = make_search(csv_data, num_solutions=6)
    seen = {}
    for _ in range(200):
        search.run(1)
        seen[str(search.machine_sequences())] = search.makespan

    solutions = search.solutions()

    assert [makespan for makespan, _, _ in solutions] == sorted(seen.values())[:6]
    assert not any(is_initial_solution for _, _, is_initial_solution in solutions)
    for makespan, operations, _ in solutions:
        assert operations.dtype == np.intc and operations.flags['C_CONTIGUOUS']
        assert Solution(csv_data, operations).makespan == makespan
    assert search.best_makespan == solutions[0][0]


def test_solutions_before_the_first_iteration(mk01):
    search, initial_solution = make_search(mk01, num_solutions=4)

    ((makespan, operations, is_initial_solution),) = search.solutions()

    assert is_initial_solution
    assert makespan == initial_solution.makespan
    assert Solution(mk01, operations).makespan == initial_solution.makespan
    assert search.best_iteration == -1


def test_recorded_series(mk01):
    search, _ = make_search(mk01, tabu_list_size=7, neighborhood_size=40, count_tabu_moves=True)
    makespans, evaluations, tabu_moves = np.zeros(120), np.zeros(120, dtype=np.intc), np.zeros(120, dtype=np.intc)

    search.run(100, makespans, evaluations, tabu_moves)

    assert makespans[99] == search.makespan and makespans[100] == 0
    assert makespans[search.best_iteration] == search.best_makespan == makespans[:100].min()
    assert 2 <= evaluations[:100].min() and evaluations[:100].max() <= 40
    # one move per iteration becomes tabu, for 7, 14 or 21 iterations
    assert list(tabu_moves[:7]) == [1, 2, 3, 4, 5, 6, 7]
    assert 1 <= tabu_moves[:100].min() and tabu_moves[:100].max() <= 21


def test_recording_needs_room_for_every_iteration(mk01):
    search, _ = make_search(mk01, count_tabu_moves=True)
    short = np.zeros(5, dtype=np.intc)

    with pytest.raises(ValueError, match='shorter'):
        search.run(6, np.zeros(6), short, np.zeros(6, dtype=np.intc))
    with pytest.raises(ValueError, match='all three'):
        search.run(5, np.zeros(5))

    assert search.iterations == 0


def test_same_seed_gives_the_same_search(mk01):
    first, _ = make_search(mk01, seed=7)
    second, _ = make_search(mk01, seed=7)
    first.run(80)
    second.run(80)

    np.testing.assert_array_equal(first.operations(), second.operations())


def get_critical_operations(data, operations):
    """An operation is on a longest path if the makespan grows with its processing time."""
    makespan = Solution(data, operations).makespan
    critical = []
    for job, task, _, machine in operations:
        op = data.job_task_index_matrix[job, task]
        processing_times = data.task_processing_times_matrix.copy()
        processing_times[op, machine] += 0.25
        machine_makespans = compute_machine_makespans(
            operations, processing_times, data.sequence_dependency_matrix, data.job_task_index_matrix
        )
        if max(machine_makespans) == pytest.approx(makespan + 0.25, rel=1e-12):
            critical.append(op)
    return critical


def get_position(machine_sequences, op):
    for machine, sequence in enumerate(machine_sequences):
        if op in sequence:
            index = sequence.index(op)
            return machine, sequence[index - 1] if index > 0 else -1


def without(machine_sequences, op):
    return [[other for other in sequence if other != op] for sequence in machine_sequences]


@pytest.mark.parametrize('seeds', [range(1, 11), range(11, 21), range(21, 31)], ids=str)
def test_every_move_is_the_best_one_of_a_critical_operation(mk01, seeds):
    """
    Without a tabu rule and without a limit, no other place of the operation that moves gives a shorter schedule.
    The search looks at an interval of every machine only, insertions_of at all places. An interval that is too small by
    one place shows in few of the moves, so this takes many searches.
    """
    for seed in seeds:
        initial_solution = SolutionFactory(mk01, seed=seed).get_solution()
        search = CriticalPathSearch(mk01, initial_solution.operation_2d_array, Rng(seed), 1, 0, 100_000, 1.0, 0)
        check_moves(mk01, search, iterations=20)


def check_moves(data, search, iterations):
    for _ in range(iterations):
        before, makespan = search.machine_sequences(), search.makespan
        listed = {op: search.insertions_of(op) for op in get_critical_operations(data, search.operations())}
        search.run(1)
        after = search.machine_sequences()

        # Every operation that this may have been the move of. If two neighbors swap their places, it is one of the two.
        moved = [op for op in listed if after != before and without(after, op) == without(before, op)]
        assert moved
        best_makespans = []
        for op in moved:
            machine, _ = get_position(before, op)
            # The best place of its own machine may be the one where the operation is now, which it cannot get again.
            best_makespans.append(
                min(
                    (bound for (other, _), (_, bound) in listed[op].items() if other != machine or bound < makespan),
                    default=search.makespan,
                )
            )
        assert search.makespan <= max(best_makespans) * (1 + 1e-9)


def test_tabu_rule_keeps_the_search_from_going_in_circles(mk01):
    def count_schedules(tabu_list_size):
        search, _ = make_search(mk01, tabu_list_size=tabu_list_size)
        schedules = set()
        for _ in range(300):
            search.run(1)
            schedules.add(str(search.machine_sequences()))
        return len(schedules)

    # 71 and 293 when this was written
    assert count_schedules(0) < 150 < 250 < count_schedules(20)


@pytest.mark.parametrize('change', ['repeated', 'job', 'task'])
def test_initial_solution_without_every_operation(tmp_path, change):
    """
    A search that took one of these lists would read uninitialized memory: the operation that is missing would get a
    place at the end of the first machine, so that the schedule looks complete.
    """
    data = SpreadsheetData(*write_instance(tmp_path, [(job, 0, 0, [0, 1, 2], 10) for job in range(4)], [1, 1, 1]))
    operations = np.array([[0, 0, 0, 0], [1, 0, 0, 1], [2, 0, 0, 1], [3, 0, 0, 2]], dtype=np.intc)
    operations[3, :2] = {'repeated': (1, 0), 'job': (-1, 0), 'task': (3, -1)}[change]

    with pytest.raises(ValueError, match='every operation exactly once'):
        CriticalPathSearch(data, operations, Rng(1), 1, 20, 200, 0.8, 100)


def test_initial_solution_that_is_read_only(mk01):
    operations = SolutionFactory(mk01, seed=1).get_solution().operation_2d_array
    operations.setflags(write=False)

    search = CriticalPathSearch(mk01, operations, Rng(1), 1, 20, 200, 0.8, 100)

    assert search.makespan == Solution(mk01, operations.copy()).makespan


def test_initial_solution_on_a_machine_that_the_task_cannot_use(mk01):
    operations = SolutionFactory(mk01, seed=1).get_solution().operation_2d_array.copy()
    job, task = operations[0, :2]
    op = mk01.job_task_index_matrix[job, task]
    operations[0, 3] = np.flatnonzero(mk01.task_processing_times_matrix[op] < 0)[0]

    with pytest.raises(ValueError, match='cannot use'):
        CriticalPathSearch(mk01, operations, Rng(1), 1, 20, 200, 0.8, 100)
