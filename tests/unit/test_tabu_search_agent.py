"""
TabuSearchAgent and the tabu search methods of Solver: parameters, the solutions and benchmark results they keep,
the time limit, and what an iteration-bound search must not do.
"""

import _thread
import pickle
import sys
import threading
import time
import warnings

import numpy as np
import pytest

from JSSP import FJSData, SolutionFactory, Solver
from JSSP.tabu_search import TabuSearchAgent, ts
from tests.schedule_checker import check_solution, read_fjs_instance
from tests.util import fjs_data

MK01 = fjs_data / 'Brandimarte' / 'Brandimarte_Mk01.fjs'


@pytest.fixture(scope='module')
def mk01():
    return FJSData(MK01)


@pytest.fixture(scope='module')
def initial_solution(mk01):
    return SolutionFactory(mk01, seed=1).get_solution()


@pytest.fixture
def workers_in_this_process(monkeypatch):
    """Runs the agents of a Solver in this process, which takes less time than starting worker processes."""
    import contextlib

    from JSSP import solver as solver_module

    @contextlib.contextmanager
    def start_workers(ts_agents, verbose=False):
        yield ts_agents

    def collect_results(ts_agents, callback, verbose=False):
        for ts_agent in ts_agents:
            ts_agent.start()
        return list(ts_agents)

    monkeypatch.setattr(solver_module, 'start_workers', start_workers)
    monkeypatch.setattr(solver_module, 'collect_results', collect_results)


# ---------------------------------------------------------------------------------------------------------------------
# parameters
# ---------------------------------------------------------------------------------------------------------------------


def test_defaults(initial_solution):
    ts_agent = TabuSearchAgent(1, False, initial_solution)

    assert ts_agent.tabu_list_size == 20
    assert ts_agent.neighborhood_size == 300
    assert ts_agent.probability_change_machine == 0.8
    assert ts_agent.reset_threshold == 100
    assert ts_agent.num_solutions_to_find == 1


@pytest.mark.parametrize(
    'parameters',
    [
        {'tabu_list_size': -1},
        {'tabu_list_size': 2.5},
        {'tabu_list_size': 10**12},
        {'neighborhood_size': 0},
        {'neighborhood_size': -300},
        {'neighborhood_size': '300'},
        {'neighborhood_size': 2**31},
        {'reset_threshold': -1},
        {'reset_threshold': None},
        {'probability_change_machine': -0.1},
        {'probability_change_machine': 1.1},
        {'probability_change_machine': float('nan')},
    ],
    ids=str,
)
def test_parameter_out_of_range(mk01, initial_solution, parameters):
    name = next(iter(parameters))

    with pytest.raises(ValueError, match=name):
        TabuSearchAgent(1, False, initial_solution, **parameters)
    # the Solver finds out before it starts a process
    with pytest.raises(ValueError, match=name):
        Solver(mk01).tabu_search_iter(1, **parameters)
    with pytest.raises(ValueError, match=name):
        Solver(mk01).tabu_search_time(0.01, **parameters)


@pytest.mark.parametrize('number', [0, -1, 1.5, True])
def test_number_of_solutions_out_of_range(mk01, initial_solution, number):
    with pytest.raises(ValueError, match='num_solutions_to_find'):
        TabuSearchAgent(1, False, initial_solution, num_solutions_to_find=number)
    # the message has the name of the parameter of Solver as well
    with pytest.raises(ValueError, match='num_solutions_per_process'):
        Solver(mk01).tabu_search_iter(1, num_solutions_per_process=number)


def test_numpy_integers_are_whole_numbers(initial_solution):
    ts_agent = TabuSearchAgent(
        np.int64(3), False, initial_solution, tabu_list_size=np.int32(5), neighborhood_size=np.int64(50)
    )

    assert ts_agent.start().makespan <= initial_solution.makespan


def test_neighborhood_wait_of_the_agent_is_deprecated(initial_solution):
    with pytest.warns(DeprecationWarning, match='neighborhood_wait has no effect') as caught:
        TabuSearchAgent(1, False, initial_solution, 1, 20, 300, 0.1)

    # the warning points at the caller
    assert [warning.filename for warning in caught] == [__file__]


@pytest.mark.parametrize('method, limit', [('tabu_search_iter', 2), ('tabu_search_time', 0.01)])
def test_neighborhood_wait_of_the_solver_is_deprecated(mk01, workers_in_this_process, method, limit):
    solver = Solver(mk01)

    with pytest.warns(DeprecationWarning, match='neighborhood_wait has no effect') as caught:
        getattr(solver, method)(limit, num_processes=1, neighborhood_wait=5)

    assert [warning.filename for warning in caught] == [__file__]
    assert solver.solution is not None


def test_no_warning_without_neighborhood_wait(mk01, workers_in_this_process):
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        Solver(mk01).tabu_search_iter(2, num_processes=1)
        Solver(mk01).tabu_search_time(0.01, num_processes=1)


# ---------------------------------------------------------------------------------------------------------------------
# solutions
# ---------------------------------------------------------------------------------------------------------------------


def test_all_solutions_are_the_best_different_schedules(initial_solution):
    ts_agent = TabuSearchAgent(200, False, initial_solution, num_solutions_to_find=5, seed=3)

    best_solution = ts_agent.start()

    instance = read_fjs_instance(MK01)
    makespans = [check_solution(instance, solution) for solution in ts_agent.all_solutions]
    assert len(makespans) == 5
    assert makespans == sorted(makespans)
    assert best_solution is ts_agent.best_solution is ts_agent.all_solutions[0]
    assert best_solution.makespan < initial_solution.makespan
    for index, solution in enumerate(ts_agent.all_solutions):
        assert solution.operation_2d_array.dtype == np.intc and solution.operation_2d_array.flags['C_CONTIGUOUS']
        assert solution not in ts_agent.all_solutions[:index]


def test_fewer_solutions_than_asked_for(initial_solution):
    """Two iterations see three schedules, the initial one included."""
    ts_agent = TabuSearchAgent(2, False, initial_solution, num_solutions_to_find=10, seed=3)

    ts_agent.start()

    assert len(ts_agent.all_solutions) == 3
    assert initial_solution in ts_agent.all_solutions


@pytest.mark.parametrize('time_condition', [False, True])
def test_no_iteration_returns_the_initial_solution(initial_solution, time_condition):
    ts_agent = TabuSearchAgent(0, time_condition, initial_solution, num_solutions_to_find=3, benchmark=True)

    assert ts_agent.start() is initial_solution
    assert ts_agent.all_solutions == [initial_solution]
    assert ts_agent.benchmark_iterations == 0
    assert len(ts_agent.seed_solution_makespan_v_iter) == 0
    assert ts_agent.min_makespan_coordinates == (0, initial_solution.makespan)


def test_search_that_finds_nothing_better_returns_the_initial_solution(mk01):
    solver = Solver(mk01)
    best_solution = solver.tabu_search_iter(1500, num_processes=1, seed=4)

    ts_agent = TabuSearchAgent(20, False, best_solution, tabu_list_size=0, seed=1)

    # without a tabu rule the search stays around a solution that 1500 iterations did not improve
    assert ts_agent.start() is best_solution


def test_start_twice_gives_the_same_result(initial_solution):
    ts_agent = TabuSearchAgent(100, False, initial_solution, num_solutions_to_find=3, benchmark=True, seed=3)

    ts_agent.start()
    first = pickle.loads(pickle.dumps(ts_agent))
    ts_agent.start()

    assert ts_agent.all_solutions == first.all_solutions
    assert len(ts_agent.seed_solution_makespan_v_iter) == 100
    np.testing.assert_array_equal(ts_agent.seed_solution_makespan_v_iter, first.seed_solution_makespan_v_iter)


@pytest.mark.parametrize('benchmark', [False, True])
def test_agent_pickles_before_and_after_the_search(initial_solution, benchmark):
    ts_agent = TabuSearchAgent(50, False, initial_solution, num_solutions_to_find=2, benchmark=benchmark, seed=3)

    copy = pickle.loads(pickle.dumps(ts_agent))
    copy.start()
    after = pickle.loads(pickle.dumps(copy, protocol=-1))
    ts_agent.start()

    assert after.all_solutions == ts_agent.all_solutions
    assert after.best_solution.makespan == ts_agent.best_solution.makespan
    assert vars(after).keys() == vars(ts_agent).keys()
    if benchmark:
        np.testing.assert_array_equal(after.tabu_size_v_iter, ts_agent.tabu_size_v_iter)


def test_start_puts_the_agent_into_a_queue(initial_solution):
    import queue

    results = queue.Queue()
    ts_agent = TabuSearchAgent(5, False, initial_solution, seed=3)

    ts_agent.start(results)

    assert pickle.loads(results.get_nowait()).best_solution == ts_agent.best_solution


# ---------------------------------------------------------------------------------------------------------------------
# benchmark results
# ---------------------------------------------------------------------------------------------------------------------


def test_benchmark_results(initial_solution):
    ts_agent = TabuSearchAgent(
        400,
        False,
        initial_solution,
        tabu_list_size=10,
        neighborhood_size=60,
        reset_threshold=50,
        benchmark=True,
        seed=3,
    )

    ts_agent.start()

    makespans = ts_agent.seed_solution_makespan_v_iter
    assert ts_agent.benchmark_iterations == 400
    assert len(makespans) == len(ts_agent.neighborhood_size_v_iter) == len(ts_agent.tabu_size_v_iter) == 400
    iteration, makespan = ts_agent.min_makespan_coordinates
    assert makespan == ts_agent.best_solution.makespan == makespans.min()
    # the first iteration with that makespan
    assert iteration == np.argmin(makespans)
    assert 2 <= ts_agent.neighborhood_size_v_iter.min() and ts_agent.neighborhood_size_v_iter.max() <= 60
    # the tenure is 10 iterations, and 20 and 30 while the search does not improve
    assert list(ts_agent.tabu_size_v_iter[:10]) == list(range(1, 11))
    assert 10 < ts_agent.tabu_size_v_iter.max() <= 30


def test_benchmark_does_not_change_the_search(initial_solution):
    plain = TabuSearchAgent(150, False, initial_solution, num_solutions_to_find=3, seed=3)
    benchmark = TabuSearchAgent(150, False, initial_solution, num_solutions_to_find=3, seed=3, benchmark=True)

    assert plain.start() == benchmark.start()
    assert plain.all_solutions == benchmark.all_solutions
    assert not hasattr(plain, 'benchmark_iterations')


def test_tenure_of_zero_makes_no_move_tabu(initial_solution):
    ts_agent = TabuSearchAgent(50, False, initial_solution, tabu_list_size=0, benchmark=True, seed=3)

    ts_agent.start()

    assert not ts_agent.tabu_size_v_iter.any()


# ---------------------------------------------------------------------------------------------------------------------
# the clock
# ---------------------------------------------------------------------------------------------------------------------


class NoClock:
    def __getattr__(self, name):
        raise AssertionError(f'time.{name} was used')


@pytest.mark.parametrize('seed', [None, 3], ids=['without seed', 'with seed'])
def test_iteration_bound_search_does_not_look_at_the_clock(initial_solution, monkeypatch, seed):
    monkeypatch.setattr(ts, 'time', NoClock())
    ts_agent = TabuSearchAgent(30, False, initial_solution, seed=seed, benchmark=True)

    ts_agent.start()

    assert ts_agent.benchmark_iterations == 30


def test_solver_repeats_a_search_that_had_no_seed(mk01, workers_in_this_process):
    solver, again = Solver(mk01), Solver(mk01)

    solver.tabu_search_iter(100, num_processes=2, num_solutions_per_process=2)
    again.tabu_search_iter(100, num_processes=2, num_solutions_per_process=2, seed=solver.seed)

    assert [agent.all_solutions for agent in again.ts_agent_list] == [
        agent.all_solutions for agent in solver.ts_agent_list
    ]


def test_iterations_are_made_in_several_calls(initial_solution, monkeypatch):
    """So that Ctrl-C gets a chance. The number of iterations per call depends on the size of the instance only."""
    calls = []

    class Search(ts.CriticalPathSearch):
        def run(self, iterations, *series):
            calls.append(iterations)
            super().run(iterations, *series)

    monkeypatch.setattr(ts, 'CriticalPathSearch', Search)
    monkeypatch.setattr(ts, '_OPERATIONS_PER_CALL', 55 * 300 * 40)
    ts_agent = TabuSearchAgent(100, False, initial_solution, seed=3)
    expected = TabuSearchAgent(100, False, initial_solution, seed=3)

    ts_agent.start()
    monkeypatch.setattr(ts, '_OPERATIONS_PER_CALL', 1)
    expected.start()

    # Mk01 has 55 operations
    assert calls[:3] == [40, 40, 20] and calls[3:] == [1] * 100
    assert ts_agent.all_solutions == expected.all_solutions


def test_number_of_iterations_that_is_not_whole(initial_solution):
    ts_agent = TabuSearchAgent(2.5, False, initial_solution, benchmark=True)

    ts_agent.start()

    assert ts_agent.benchmark_iterations == 3


def test_time_bound_search_keeps_its_time(initial_solution):
    ts_agent = TabuSearchAgent(0.3, True, initial_solution, benchmark=True)

    start_time = time.perf_counter()
    ts_agent.start()
    seconds = time.perf_counter() - start_time

    assert ts_agent.benchmark_iterations > 0
    # It stops within milliseconds of 0.3 seconds. The upper limit is far away, because the test must not fail on a
    # machine that is busy; it is there for a search that does not stop at all.
    assert 0.3 <= seconds < 10


@pytest.mark.skipif(sys.gettrace() is not None, reason='while coverage is measured the interrupt can get lost')
@pytest.mark.parametrize('time_condition, limit', [(False, 3_000_000), (True, 60)], ids=['iterations', 'time'])
def test_keyboard_interrupt_stops_a_search(initial_solution, time_condition, limit):
    """Ctrl-C arrives while the search runs without the interpreter lock, and is noticed between two calls of it."""
    ts_agent = TabuSearchAgent(limit, time_condition, initial_solution, seed=3)
    timer = threading.Timer(0.2, _thread.interrupt_main)

    # without the interrupt the search would take about a minute, and the test would fail
    start_time = time.perf_counter()
    timer.start()
    try:
        with pytest.raises(KeyboardInterrupt):
            ts_agent.start()
    finally:
        # if start() raises something else, the interrupt must not hit another test
        timer.cancel()

    assert time.perf_counter() - start_time < 30
    assert ts_agent.best_solution is None
