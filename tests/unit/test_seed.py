"""
A seed repeats a search that is bounded by iterations: same solutions for the same seed, whatever starts the worker
processes, however many there are and whichever finishes first. Nothing uses the global random states.
"""

import contextlib
import hashlib
import inspect
import multiprocessing
import os
import pickle
import random
import subprocess
import sys
import threading
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from JSSP import FJSData, SolutionFactory, Solver, SpreadsheetData
from JSSP import solver as solver_module
from JSSP._rng import Rng
from JSSP.genetic_algorithm import GASelectionEnum, GeneticAlgorithmAgent, ga
from JSSP.genetic_algorithm._ga_helpers import crossover
from JSSP.tabu_search import TabuSearchAgent, ts
from JSSP.tabu_search._generate_neighbor import generate_neighbor

MK01 = Path(__file__).parents[2] / 'data/fjs_data/Brandimarte/Brandimarte_Mk01.fjs'

# No test may hang if a search does. Everything here takes a few seconds at most.
TIME_LIMIT = 60

# The time limit needs a second thread, and forking a process with threads is a warning since Python 3.12.
pytestmark = pytest.mark.filterwarnings('ignore:.*fork:DeprecationWarning')

START_METHODS = [
    method
    for method in multiprocessing.get_all_start_methods()
    # macOS offers fork, but its system libraries do not support it
    if not (method == 'fork' and sys.platform == 'darwin')
]

SEED = 2026

# Small searches that still make every kind of random choice: a reset_threshold of 2 forces random moves.
TS_PARAMETERS = {'num_processes': 2, 'neighborhood_size': 40, 'reset_threshold': 2, 'num_solutions_per_process': 2}
TS_ITERATIONS = 80
GA_PARAMETERS = {'population_size': 20, 'selection_size': 4}
GA_ITERATIONS = 6

# Results for SEED on Brandimarte Mk01, see digest(). They are the same on every platform and with every version of
# numpy that JSSP supports. They change only if the algorithms change, or the way they draw their random numbers.
PINNED_TS_MAKESPAN = 43.0
PINNED_TS_INITIAL_SOLUTIONS = ['3373216917c14630', 'b4ef595e49cbbe1f']
PINNED_TS_SOLUTIONS = ['dbe724ca727aee32', '5d780dd5f04c8996']
PINNED_GA_MAKESPAN = 71.0
PINNED_GA_SOLUTION = '39f25d0968b8e1d8'
PINNED_GA_POPULATION = 'd7626a2444c3f3da'
PINNED_CSV_GA_MAKESPAN = '0x1.ac566f2794d82p+12'
PINNED_CSV_GA_SOLUTION = 'e45d6a5bff4f34b1'


def digest(*solutions):
    """A short name for the operations of one or more solutions, the same on every platform."""
    sha = hashlib.sha256()
    for solution in solutions:
        sha.update(np.ascontiguousarray(solution.operation_2d_array, dtype='<i4').tobytes())
    return sha.hexdigest()[:16]


def ts_digests(solver):
    return [digest(*ts_agent.all_solutions) for ts_agent in solver.ts_agent_list]


def initial_digests(solver):
    return [digest(ts_agent.initial_solution) for ts_agent in solver.ts_agent_list]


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


@pytest.fixture(params=START_METHODS)
def start_method(request):
    previous = multiprocessing.get_start_method(allow_none=True)
    multiprocessing.set_start_method(request.param, force=True)
    yield request.param
    multiprocessing.set_start_method(previous, force=True)


@pytest.fixture(params=['first worker finishes first', 'last worker finishes first'])
def workers_in_this_process(request, monkeypatch):
    """
    Runs the tabu search agents of a Solver in this process instead of in worker processes, in one order or the other.
    A process takes much longer to start than these searches take.
    """

    @contextlib.contextmanager
    def start_workers(ts_agents, verbose=False):
        yield ts_agents

    def collect_results(ts_agents, callback, verbose=False):
        in_order = ts_agents if request.param.startswith('first') else ts_agents[::-1]
        for ts_agent in in_order:
            ts_agent.start()
        return list(ts_agents)

    monkeypatch.setattr(solver_module, 'start_workers', start_workers)
    monkeypatch.setattr(solver_module, 'collect_results', collect_results)


def tabu_search(data, seed=SEED, iterations=TS_ITERATIONS, **parameters):
    solver = Solver(data)
    with_time_limit(lambda: solver.tabu_search_iter(iterations, seed=seed, **{**TS_PARAMETERS, **parameters}))
    return solver


def genetic_algorithm(data, seed=SEED, iterations=GA_ITERATIONS, **parameters):
    solver = Solver(data)
    with_time_limit(lambda: solver.genetic_algorithm_iter(iterations, seed=seed, **{**GA_PARAMETERS, **parameters}))
    return solver


# ---------------------------------------------------------------------------------------------------------------------
# tabu search
# ---------------------------------------------------------------------------------------------------------------------


def test_tabu_search_result_for_a_seed_with_real_workers(mk01, start_method):
    solver = tabu_search(mk01)

    assert solver.solution.makespan == PINNED_TS_MAKESPAN
    assert initial_digests(solver) == PINNED_TS_INITIAL_SOLUTIONS
    assert ts_digests(solver) == PINNED_TS_SOLUTIONS


@pytest.mark.parametrize('flags', [{}, {'benchmark': True}, {'verbose': True}], ids=['plain', 'benchmark', 'verbose'])
def test_tabu_search_result_for_a_seed(mk01, workers_in_this_process, flags):
    solver = tabu_search(mk01, **flags)

    assert solver.solution.makespan == PINNED_TS_MAKESPAN
    assert initial_digests(solver) == PINNED_TS_INITIAL_SOLUTIONS
    assert ts_digests(solver) == PINNED_TS_SOLUTIONS


def test_search_for_the_pinned_result_makes_forced_moves(mk01, workers_in_this_process, monkeypatch):
    """The random choice of a worse solution is rare, and the pinned result has to cover it."""
    forced_moves = []

    class CountingRng(Rng):
        def below(self, n):
            forced_moves.append(n)
            return super().below(n)

    monkeypatch.setattr(ts, 'Rng', CountingRng)

    solver = tabu_search(mk01)

    assert ts_digests(solver) == PINNED_TS_SOLUTIONS
    assert len(forced_moves) >= 2


def test_tabu_search_with_another_seed(mk01, workers_in_this_process):
    solver = tabu_search(mk01, seed=SEED + 1)

    assert set(initial_digests(solver)).isdisjoint(PINNED_TS_INITIAL_SOLUTIONS)
    assert set(ts_digests(solver)).isdisjoint(PINNED_TS_SOLUTIONS)


def test_tabu_search_workers_differ_from_each_other(mk01, workers_in_this_process):
    solver = tabu_search(mk01, num_processes=4)

    assert len(set(initial_digests(solver))) == 4
    assert len(set(ts_digests(solver))) == 4


def test_more_processes_leave_the_first_ones_alone(mk01, workers_in_this_process):
    solver = tabu_search(mk01, num_processes=3)

    assert initial_digests(solver)[:2] == PINNED_TS_INITIAL_SOLUTIONS
    assert ts_digests(solver)[:2] == PINNED_TS_SOLUTIONS


def test_same_initial_solution_gives_different_searches(mk01, workers_in_this_process):
    """Every worker has its own random numbers, also if all of them start from the same solution."""
    initial_solution = SolutionFactory(mk01, seed=1).get_solution()

    solver = tabu_search(mk01, initial_solutions=[initial_solution] * 3, num_processes=3)

    assert initial_digests(solver) == [digest(initial_solution)] * 3
    assert len(set(ts_digests(solver))) == 3


def test_given_initial_solutions_do_not_change_the_others(mk01, workers_in_this_process):
    initial_solution = SolutionFactory(mk01, seed=1).get_solution()

    solver = tabu_search(mk01, initial_solutions=[initial_solution])

    assert initial_digests(solver) == [digest(initial_solution), PINNED_TS_INITIAL_SOLUTIONS[1]]


def test_tabu_search_agent_repeats_in_any_process(mk01, workers_in_this_process):
    """What an agent finds depends on its seed, its initial solution and its parameters, and on nothing else."""
    solver = tabu_search(mk01)

    for ts_agent in solver.ts_agent_list:
        copy = pickle.loads(pickle.dumps(ts_agent))
        copy.start()
        assert digest(*copy.all_solutions) == digest(*ts_agent.all_solutions)

        again = TabuSearchAgent(
            TS_ITERATIONS,
            False,
            ts_agent.initial_solution,
            num_solutions_to_find=2,
            neighborhood_size=40,
            reset_threshold=2,
            seed=ts_agent.seed,
        )
        again.start()
        assert digest(*again.all_solutions) == digest(*ts_agent.all_solutions)


def test_time_bound_tabu_search_starts_from_the_seed(mk01, workers_in_this_process):
    solver = Solver(mk01)

    with_time_limit(lambda: solver.tabu_search_time(0, seed=SEED, **TS_PARAMETERS))

    assert initial_digests(solver) == PINNED_TS_INITIAL_SOLUTIONS


# ---------------------------------------------------------------------------------------------------------------------
# the clock
# ---------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    'time_condition, seed, attempts',
    [
        pytest.param(False, 5, 120, id='iterations with seed'),
        pytest.param(False, None, None, id='iterations without seed'),
        pytest.param(True, 5, None, id='time with seed'),
        pytest.param(True, None, None, id='time without seed'),
    ],
)
def test_which_searches_count_attempts_instead_of_seconds(mk01, time_condition, seed, attempts):
    initial_solution = SolutionFactory(mk01, seed=1).get_solution()

    ts_agent = TabuSearchAgent(1, time_condition, initial_solution, neighborhood_size=30, seed=seed)

    assert ts_agent.neighborhood_attempts == attempts


def test_solver_keeps_the_clock_without_a_seed(mk01, workers_in_this_process):
    assert [a.neighborhood_attempts for a in tabu_search(mk01, seed=None).ts_agent_list] == [None, None]
    assert [a.neighborhood_attempts for a in tabu_search(mk01, seed=3).ts_agent_list] == [160, 160]


@pytest.fixture
def four_operations():
    """Two jobs of two operations each on one machine: six solutions, so no solution has 40 different neighbors."""
    return SpreadsheetData(
        None,
        pd.DataFrame({'Machine': [0], 'RunSpeed': [10]}),
        pd.DataFrame(
            [(0, 0, 0, '[0]', 20), (0, 1, 1, '[0]', 20), (1, 0, 0, '[0]', 30), (1, 1, 1, '[0]', 30)],
            columns=['Job', 'Task', 'Sequence', 'Usable_Machines', 'Pieces'],
        ),
    )


@pytest.fixture
def count_neighbors(monkeypatch):
    calls = []
    generate = ts.generate_neighbor

    def counting(*args):
        calls.append(1)
        return generate(*args)

    monkeypatch.setattr(ts, 'generate_neighbor', counting)
    return calls


@pytest.mark.parametrize('neighborhood_wait', [0, 3600], ids=['no time', 'an hour'])
def test_seeded_search_ignores_the_clock(four_operations, count_neighbors, neighborhood_wait):
    """Not enough different neighbors: only the number of attempts can end the neighborhood, after 4 * 40 of them."""
    initial_solution = SolutionFactory(four_operations, seed=1).get_solution()
    ts_agent = TabuSearchAgent(
        3, False, initial_solution, neighborhood_size=40, neighborhood_wait=neighborhood_wait, seed=7
    )

    with_time_limit(ts_agent.start)

    assert len(count_neighbors) == 3 * 160
    assert ts_agent.best_solution.makespan == 10


def test_unseeded_search_keeps_to_the_clock(four_operations, count_neighbors):
    initial_solution = SolutionFactory(four_operations, seed=1).get_solution()
    ts_agent = TabuSearchAgent(3, False, initial_solution, neighborhood_size=40, neighborhood_wait=0)

    with_time_limit(ts_agent.start)

    # no time to wait for a neighborhood, so not a single attempt
    assert len(count_neighbors) == 0
    assert ts_agent.best_solution == initial_solution


def test_seeded_search_on_an_instance_with_few_neighbors_repeats(four_operations, workers_in_this_process):
    assert ts_digests(tabu_search(four_operations)) == ts_digests(tabu_search(four_operations))


# ---------------------------------------------------------------------------------------------------------------------
# genetic algorithm
# ---------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize('flags', [{}, {'benchmark': True}, {'verbose': True}], ids=['plain', 'benchmark', 'verbose'])
def test_genetic_algorithm_result_for_a_seed(mk01, flags):
    solver = genetic_algorithm(mk01, **flags)

    assert solver.solution.makespan == PINNED_GA_MAKESPAN
    assert digest(solver.solution) == PINNED_GA_SOLUTION
    assert digest(*solver.ga_agent.result_population) == PINNED_GA_POPULATION


def test_genetic_algorithm_result_with_setup_times(csv_data):
    """This instance has processing times that are not whole numbers, and infeasible children."""
    solver = genetic_algorithm(csv_data)

    assert solver.solution.makespan.hex() == PINNED_CSV_GA_MAKESPAN
    assert digest(solver.solution) == PINNED_CSV_GA_SOLUTION


def test_genetic_algorithm_with_another_seed(mk01):
    solver = genetic_algorithm(mk01, seed=SEED + 1)

    assert digest(solver.solution) != PINNED_GA_SOLUTION
    assert digest(*solver.ga_agent.result_population) != PINNED_GA_POPULATION


@pytest.mark.parametrize('selection_method', list(GASelectionEnum), ids=lambda method: method.name)
def test_every_selection_method_repeats(mk01, selection_method):
    first = genetic_algorithm(mk01, selection_method_enum=selection_method)
    second = genetic_algorithm(mk01, selection_method_enum=selection_method)
    other = genetic_algorithm(mk01, selection_method_enum=selection_method, seed=SEED + 1)

    assert digest(*first.ga_agent.result_population) == digest(*second.ga_agent.result_population)
    assert digest(*first.ga_agent.result_population) != digest(*other.ga_agent.result_population)


@pytest.mark.parametrize('selection_method', list(GASelectionEnum), ids=lambda method: method.name)
def test_selection_method_draws_from_the_generator_it_is_given(selection_method):
    class Individual:
        def __init__(self, makespan):
            self.makespan = makespan

    population = [Individual(makespan) for makespan in range(10, 110, 10)]

    def selections(rng):
        return [selection_method(population[:], 3, rng).makespan for _ in range(30)]

    assert selections(Rng(1)) == selections(Rng(1))
    assert selections(Rng(1)) != selections(Rng(2))


def test_selection_method_of_the_user_gets_two_arguments(mk01):
    calls = []

    def select_first(*args, **kwargs):
        calls.append((len(args), kwargs))
        return args[0].pop(0)

    first = genetic_algorithm(mk01, iterations=2, selection_method_enum=select_first)
    second = genetic_algorithm(mk01, iterations=2, selection_method_enum=select_first)

    assert calls
    assert set(map(str, calls)) == {'(2, {})'}
    # it makes no random choices, so the search repeats
    assert digest(*first.ga_agent.result_population) == digest(*second.ga_agent.result_population)


def test_given_population_is_filled_up_from_the_seed(mk01):
    given = SolutionFactory(mk01, seed=1).get_n_solutions(5)

    first = genetic_algorithm(mk01, iterations=0, population=given)
    second = genetic_algorithm(mk01, iterations=0, population=given)

    assert first.ga_agent.result_population[:5] == given
    assert len(first.ga_agent.result_population) == 20
    assert digest(*first.ga_agent.result_population) == digest(*second.ga_agent.result_population)


def test_time_bound_genetic_algorithm_starts_from_the_seed(mk01):
    solver, same_seed, other_seed = Solver(mk01), Solver(mk01), Solver(mk01)

    # no time for a single generation: the result is the initial population
    solver.genetic_algorithm_time(0, seed=SEED, **GA_PARAMETERS)
    same_seed.genetic_algorithm_time(0, seed=SEED, **GA_PARAMETERS)
    other_seed.genetic_algorithm_time(0, seed=SEED + 1, **GA_PARAMETERS)

    assert digest(*solver.ga_agent.result_population) == digest(*same_seed.ga_agent.result_population)
    assert digest(*solver.ga_agent.result_population) != digest(*other_seed.ga_agent.result_population)


def test_random_solutions_that_the_genetic_algorithm_adds_repeat(mk01, monkeypatch):
    """It adds them if the parents and their children are in the next generation already, which is rare otherwise."""
    monkeypatch.setattr(ga, 'crossover', lambda parent1, *_: parent1)
    population = [SolutionFactory(mk01, seed=1).get_solution()] * 12

    def run(seed):
        agent = GeneticAlgorithmAgent(1, population, selection_size=2, seed=seed)
        with_time_limit(agent.start)
        return [digest(solution) for solution in agent.result_population]

    assert len(set(run(8))) > 5
    assert run(8) == run(8)
    assert run(8) != run(9)


def test_genetic_algorithm_agent_repeats(mk01):
    population = SolutionFactory(mk01, seed=1).get_n_solutions(12)

    def run(seed):
        agent = GeneticAlgorithmAgent(4, population, selection_size=3, seed=seed)
        with_time_limit(agent.start)
        again = digest(*agent.result_population)
        with_time_limit(agent.start)
        assert digest(*agent.result_population) == again, 'a second start has to use the seed again'
        return again

    assert run(8) == run(8)
    assert run(8) != run(9)


# ---------------------------------------------------------------------------------------------------------------------
# the seed
# ---------------------------------------------------------------------------------------------------------------------


def test_seed_sequence_can_be_used_again(mk01, workers_in_this_process):
    seed_sequence = np.random.SeedSequence(SEED)

    solvers = [genetic_algorithm(mk01, seed=seed_sequence) for _ in range(2)]
    ts_solvers = [tabu_search(mk01, seed=seed_sequence) for _ in range(2)]

    assert seed_sequence.n_children_spawned == 0
    assert [digest(solver.solution) for solver in solvers] == [PINNED_GA_SOLUTION] * 2
    assert [ts_digests(solver) for solver in ts_solvers] == [PINNED_TS_SOLUTIONS] * 2


def test_sequence_of_ints_is_a_seed(mk01):
    assert digest(genetic_algorithm(mk01, seed=[1, 2, 3]).solution) == digest(
        genetic_algorithm(mk01, seed=np.random.SeedSequence([1, 2, 3])).solution
    )


def test_solver_keeps_the_seed_it_was_given(mk01, workers_in_this_process):
    solver = Solver(mk01)
    assert solver.seed is None

    solver.genetic_algorithm_iter(1, seed=41, **GA_PARAMETERS)
    assert solver.seed == 41

    solver.tabu_search_iter(1, seed=[4, 2], **TS_PARAMETERS)
    assert solver.seed == [4, 2]


def test_solver_keeps_a_seed_that_the_caller_changes_later(mk01):
    solver, seed = Solver(mk01), [4, 2]
    solver.genetic_algorithm_iter(1, seed=seed, **GA_PARAMETERS)

    seed[1] += 1

    assert solver.seed == [4, 2]


def test_solver_keeps_the_seed_it_drew(mk01):
    solver = Solver(mk01)

    solution = solver.genetic_algorithm_iter(GA_ITERATIONS, **GA_PARAMETERS)

    assert isinstance(solver.seed, int)
    again = genetic_algorithm(mk01, seed=solver.seed)
    assert again.solution == solution
    assert digest(*again.ga_agent.result_population) == digest(*solver.ga_agent.result_population)


def test_seed_of_a_spawned_seed_sequence_repeats_the_search(mk01, workers_in_this_process):
    child = np.random.SeedSequence(SEED).spawn(3)[2]
    solver = tabu_search(mk01, seed=child)

    assert solver.seed is not child
    assert solver.seed.spawn_key == (2,)
    assert ts_digests(tabu_search(mk01, seed=solver.seed)) == ts_digests(solver)
    assert ts_digests(solver) != PINNED_TS_SOLUTIONS


def test_two_searches_without_a_seed_differ(mk01):
    first, second = genetic_algorithm(mk01, seed=None), genetic_algorithm(mk01, seed=None)

    # 128 bits from the operating system each
    assert first.seed != second.seed
    assert digest(*first.ga_agent.result_population) != digest(*second.ga_agent.result_population)


@pytest.mark.parametrize('run', ['tabu_search_iter', 'genetic_algorithm_iter'])
def test_verbose_prints_the_seed(mk01, workers_in_this_process, capsys, run):
    solver = Solver(mk01)
    parameters = TS_PARAMETERS if run == 'tabu_search_iter' else GA_PARAMETERS

    getattr(solver, run)(1, verbose=True, **parameters)
    drawn = solver.seed
    getattr(solver, run)(1, verbose=True, seed=77, **parameters)

    printed = [line for line in capsys.readouterr().out.splitlines() if line.startswith('seed')]
    assert printed == [f'seed = {drawn}', 'seed = 77']


def test_seed_parameter_is_the_last_one():
    for function in (
        Solver.tabu_search_time,
        Solver.tabu_search_iter,
        Solver.genetic_algorithm_time,
        Solver.genetic_algorithm_iter,
        TabuSearchAgent,
        GeneticAlgorithmAgent,
        SolutionFactory,
    ):
        last = list(inspect.signature(function).parameters.values())[-1]
        assert (last.name, last.default) == ('seed', None), function


# ---------------------------------------------------------------------------------------------------------------------
# solution factory and helpers
# ---------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    'generate',
    ['get_solution', 'get_shortest_process_time_first_solution', 'get_longest_process_time_first_solution'],
)
def test_solution_factory_repeats(csv_data, generate):
    def solutions(seed):
        factory = SolutionFactory(csv_data, seed=seed)
        return digest(*[getattr(factory, generate)() for _ in range(5)])

    assert solutions(3) == solutions(3)
    assert solutions(3) != solutions(4)
    seed_sequence = np.random.SeedSequence(3)
    assert solutions(seed_sequence) == solutions(3)
    assert seed_sequence.n_children_spawned == 0


def test_solution_factory_goes_on_after_pickle(mk01):
    factory = SolutionFactory(mk01, seed=3)
    factory.get_solution()

    copy = pickle.loads(pickle.dumps(factory))

    assert digest(*copy.get_n_solutions(3)) == digest(*factory.get_n_solutions(3))


def test_helpers_draw_from_the_generator_they_are_given(mk01):
    parent1, parent2 = SolutionFactory(mk01, seed=1).get_n_solutions(2)
    matrices = mk01.job_task_index_matrix, mk01.usable_machines_matrix

    def children(rng):
        return digest(*[crossover(parent1, parent2, 0.8, *matrices, rng) for _ in range(20)])

    def neighbors(rng):
        return digest(*[generate_neighbor(parent1, 0.8, *matrices, rng) for _ in range(20)])

    assert children(Rng(1)) == children(Rng(1))
    assert children(Rng(1)) != children(Rng(2))
    assert neighbors(Rng(1)) == neighbors(Rng(1))
    assert neighbors(Rng(1)) != neighbors(Rng(2))


# ---------------------------------------------------------------------------------------------------------------------
# global random state and fresh interpreters
# ---------------------------------------------------------------------------------------------------------------------


def test_global_random_states_are_neither_used_nor_changed(mk01, workers_in_this_process):
    random.seed(1)
    np.random.seed(1)
    random_state, numpy_state = random.getstate(), np.random.get_state()

    solver = tabu_search(mk01)
    genetic_algorithm(mk01)
    for selection_method in GASelectionEnum:
        genetic_algorithm(mk01, iterations=1, selection_method_enum=selection_method, seed=None)
    tabu_search(mk01, iterations=1, seed=None)
    factory = SolutionFactory(mk01)
    parents = [factory.get_solution(), factory.get_shortest_process_time_first_solution()]
    crossover(*parents, 0.8, mk01.job_task_index_matrix, mk01.usable_machines_matrix)
    generate_neighbor(parents[0], 0.8, mk01.job_task_index_matrix, mk01.usable_machines_matrix)
    GASelectionEnum.TOURNAMENT(parents[:], 2)

    assert random.getstate() == random_state
    for after, before in zip(np.random.get_state(), numpy_state, strict=True):
        assert np.array_equal(after, before)

    # and another global state gives the same result
    random.seed(2)
    np.random.seed(2)
    assert ts_digests(solver) == ts_digests(tabu_search(mk01)) == PINNED_TS_SOLUTIONS


SCRIPT = """
import hashlib, random, sys
import numpy as np
from JSSP import FJSData, Solver

def digest(*solutions):
    sha = hashlib.sha256()
    for solution in solutions:
        sha.update(np.ascontiguousarray(solution.operation_2d_array, dtype='<i4').tobytes())
    return sha.hexdigest()[:16]

if __name__ == '__main__':
    random.seed(sys.argv[2])
    np.random.seed(int(sys.argv[2]))
    solver = Solver(FJSData(sys.argv[1]))
    solver.tabu_search_iter({ts_iterations}, seed={seed}, **{ts_parameters})
    print([digest(*ts_agent.all_solutions) for ts_agent in solver.ts_agent_list])
    solver.genetic_algorithm_iter({ga_iterations}, seed={seed}, **{ga_parameters})
    print(digest(solver.solution), digest(*solver.ga_agent.result_population))
"""


def test_fresh_interpreter_gives_the_same_result(tmp_path):
    """Another process, another hash seed and another global random state."""
    script = tmp_path / 'search.py'
    script.write_text(
        SCRIPT.format(
            seed=SEED,
            ts_iterations=TS_ITERATIONS,
            ts_parameters=TS_PARAMETERS,
            ga_iterations=GA_ITERATIONS,
            ga_parameters=GA_PARAMETERS,
        )
    )

    output = subprocess.run(
        [sys.executable, str(script), str(MK01), '5'],
        env={**os.environ, 'PYTHONHASHSEED': '12345'},
        capture_output=True,
        text=True,
        timeout=TIME_LIMIT,
        check=True,
    ).stdout.splitlines()

    assert output == [str(PINNED_TS_SOLUTIONS), f'{PINNED_GA_SOLUTION} {PINNED_GA_POPULATION}']
