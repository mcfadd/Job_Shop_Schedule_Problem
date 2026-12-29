"""
The annotations say that a number may be one of numpy, of every type. A small type must not limit what is calculated with
it: in numpy 2 a float plus a np.float32 is a np.float32, and an int times a np.int16 is a np.int16.
"""

from types import SimpleNamespace

import numpy as np
import pytest

from JSSP import Solver, util
from JSSP.tabu_search import TabuSearchAgent, ts

pytestmark = pytest.mark.filterwarnings('error::RuntimeWarning')

INTEGERS = [np.int8, np.uint8, np.int16, np.uint16, np.int32, np.uint32, np.int64, np.uint64]
RUNTIMES = [3, 3.0, *(number_type(3) for number_type in [np.float16, np.float32, np.float64, np.int8, np.uint64])]

# seconds since 1970, of which a np.float32 has only every 128th, and too many for a np.float16
START = 1_800_000_000.0


def get_type_name(value):
    return value.__name__ if isinstance(value, type) else type(value).__name__


@pytest.mark.parametrize('runtime', RUNTIMES, ids=get_type_name)
def test_genetic_algorithm_runs_for_the_whole_runtime(runtime, monkeypatch):
    clock = SimpleNamespace(now=START)
    monkeypatch.setattr(util, 'time', SimpleNamespace(time=lambda: clock.now))

    stop_condition = util.get_stop_condition(True, runtime, None)

    assert stop_condition(0) is False
    clock.now = START + 2.9
    assert stop_condition(0) is False
    clock.now = START + 3
    assert stop_condition(0) is True


@pytest.mark.parametrize('runtime', RUNTIMES, ids=get_type_name)
def test_tabu_search_runs_for_the_whole_runtime(runtime, csv_data_solution_factory, monkeypatch):
    # every look at the clock takes a quarter of a second
    ticks = iter(START + 0.25 * i for i in range(1000))
    looks = []

    def perf_counter():
        looks.append(next(ticks))
        return looks[-1]

    monkeypatch.setattr(ts, 'time', SimpleNamespace(perf_counter=perf_counter))
    TabuSearchAgent(runtime, True, csv_data_solution_factory.get_solution(), seed=1).start()

    # the search ends when it looks at the clock before an iteration and the time is up
    assert START + 3 <= looks[-1] <= START + 3.75


@pytest.mark.parametrize('number_type', INTEGERS, ids=get_type_name)
def test_tabu_search_with_numpy_numbers_is_the_same_search(number_type, csv_data_solution_factory):
    initial_solution = csv_data_solution_factory.get_solution()
    parameters = {
        'stopping_condition': 50,
        'num_solutions_to_find': 5,
        'tabu_list_size': 10,
        'neighborhood_size': 120,
        'probability_change_machine': 1,
        'reset_threshold': 20,
    }
    expected, agent = (
        TabuSearchAgent(time_condition=False, initial_solution=initial_solution, benchmark=True, seed=1, **numbers)
        for numbers in (parameters, {name: number_type(value) for name, value in parameters.items()})
    )

    assert agent.start() == expected.start()
    assert agent.all_solutions == expected.all_solutions
    assert agent.seed_solution_makespan_v_iter.tolist() == expected.seed_solution_makespan_v_iter.tolist()


@pytest.mark.parametrize('number_type', INTEGERS, ids=get_type_name)
def test_genetic_algorithm_with_numpy_numbers_is_the_same_search(number_type, csv_data, csv_data_solution_factory):
    # more solutions than population_size, a difference that an unsigned integer does not have
    population = csv_data_solution_factory.get_n_solutions(6)
    parameters = {'iterations': 3, 'population_size': 4, 'mutation_probability': 1, 'selection_size': 2}
    expected, solver = Solver(csv_data), Solver(csv_data)

    expected.genetic_algorithm_iter(population=population, seed=1, **parameters)
    solver.genetic_algorithm_iter(
        population=population, seed=1, **{name: number_type(value) for name, value in parameters.items()}
    )

    assert solver.ga_agent.initial_population == population
    assert solver.ga_agent.result_population == expected.ga_agent.result_population
