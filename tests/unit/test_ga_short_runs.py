from pathlib import Path

import pytest

from JSSP import FJSData, Solver
from JSSP.exception import InfeasibleSolutionException
from JSSP.genetic_algorithm import ga

instance = Path(__file__).parents[2] / 'data/fjs_data/Brandimarte/Brandimarte_Mk01.fjs'


@pytest.mark.parametrize('run', ['genetic_algorithm_time', 'genetic_algorithm_iter'])
def test_no_time_for_a_single_generation(run):
    solver = Solver(FJSData(instance))
    population = [solver.solution_factory.get_solution() for _ in range(20)]

    solution = getattr(solver, run)(0, population=population, population_size=20)

    assert solution == min(population)
    assert solver.ga_agent.result_population == population


def test_time_is_up_before_the_first_child(monkeypatch):
    def crossover(*_):
        raise InfeasibleSolutionException

    monkeypatch.setattr(ga, 'crossover', crossover)
    solver = Solver(FJSData(instance))
    population = [solver.solution_factory.get_solution() for _ in range(20)]

    solution = solver.genetic_algorithm_time(0.1, population=population, population_size=20)

    assert solution == min(population)
    assert len(solver.ga_agent.result_population) == 20
