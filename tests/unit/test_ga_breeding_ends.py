"""The genetic algorithm ends even if two parents have no child that is feasible and differs from both of them."""

import threading
from pathlib import Path

import pandas as pd
import pytest

from JSSP import FJSData, Solver, SpreadsheetData
from JSSP.genetic_algorithm import ga

instance = Path(__file__).parents[2] / 'data/fjs_data/Brandimarte/Brandimarte_Mk01.fjs'

# No test may hang if the search does. Every search here takes less than a second.
TIME_LIMIT = 30

RUNS = [
    pytest.param('genetic_algorithm_iter', 3, id='iterations'),
    pytest.param('genetic_algorithm_time', 0.2, id='time'),
]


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


@pytest.fixture
def two_solutions_solver():
    """An instance with two jobs of one operation each on one machine: it has two solutions, which are equally good."""
    data = SpreadsheetData(
        None,
        pd.DataFrame({'Machine': [0], 'RunSpeed': [10]}),
        pd.DataFrame(
            [(0, 0, 0, '[0]', 20), (1, 0, 0, '[0]', 30)],
            columns=['Job', 'Task', 'Sequence', 'Usable_Machines', 'Pieces'],
        ),
    )
    return Solver(data)


@pytest.mark.parametrize('run, stopping_condition', RUNS)
def test_instance_with_two_solutions(two_solutions_solver, run, stopping_condition):
    solver = two_solutions_solver

    solution = with_time_limit(lambda: getattr(solver, run)(stopping_condition, population_size=6, selection_size=2))

    assert solution.makespan == 5
    assert len(solver.ga_agent.result_population) == 6
    for individual in solver.ga_agent.result_population:
        assert sorted(individual.operation_2d_array.tolist()) == [[0, 0, 0, 0], [1, 0, 0, 0]]


@pytest.mark.parametrize('benchmark', [False, True])
def test_number_of_attempts_to_breed_a_child(monkeypatch, benchmark):
    calls = []

    def crossover(parent1, *_):
        calls.append(parent1)
        return parent1

    monkeypatch.setattr(ga, 'crossover', crossover)
    solver = Solver(FJSData(instance))
    # three solutions and a selection of two make one pair of parents per generation
    population = [solver.solution_factory.get_solution() for _ in range(3)]

    best = with_time_limit(
        lambda: solver.genetic_algorithm_iter(
            2, population=population, population_size=3, selection_size=2, benchmark=benchmark
        )
    )

    # two generations, two children each, 100 attempts for a child
    assert len(calls) == 2 * 2 * 100
    assert best == min(population)
    assert len(solver.ga_agent.result_population) == 3


def test_time_is_checked_after_a_child_that_equals_a_parent(monkeypatch):
    monkeypatch.setattr(ga, 'crossover', lambda parent1, *_: parent1)
    # only the clock can end the search for a child
    monkeypatch.setattr(ga, '_MAX_BREEDING_ATTEMPTS', 10**12)
    solver = Solver(FJSData(instance))
    population = [solver.solution_factory.get_solution() for _ in range(3)]

    best = with_time_limit(
        lambda: solver.genetic_algorithm_time(0.2, population=population, population_size=3, selection_size=2)
    )

    assert best == min(population)
    assert sorted(solver.ga_agent.result_population) == sorted(population)
