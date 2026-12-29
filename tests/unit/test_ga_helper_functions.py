import pytest

from JSSP import data
from JSSP.genetic_algorithm._ga_helpers import crossover
from JSSP.genetic_algorithm.ga import _fitness_proportionate_selection, _random_selection, _tournament_selection
from JSSP.solution import SolutionFactory
from tests.util import sample_fjs_instances


@pytest.fixture
def population(csv_data_solution_factory):
    return [csv_data_solution_factory.get_solution() for _ in range(100)]


def test_tournament_selection(population):
    selection_size = 5
    while len(population) > selection_size:
        parent = _tournament_selection(population, selection_size)
        assert parent not in population


@pytest.mark.parametrize('select', [_fitness_proportionate_selection, _random_selection])
def test_selection(population, select):
    while len(population) > 0:
        parent = select(population)
        assert parent not in population


@pytest.mark.parametrize('fjs_instance', sample_fjs_instances)
def test_crossover(fjs_instance):
    # crossover raises InfeasibleSolutionException if the child is infeasible
    probability_mutation = 0.5

    instance_data = data.FJSData(fjs_instance)
    factory = SolutionFactory(instance_data)
    for _ in range(50):
        parent1 = factory.get_solution()
        parent2 = factory.get_solution()
        crossover(
            parent1,
            parent2,
            probability_mutation,
            instance_data.job_task_index_matrix,
            instance_data.usable_machines_matrix,
        )
        crossover(
            parent2,
            parent1,
            probability_mutation,
            instance_data.job_task_index_matrix,
            instance_data.usable_machines_matrix,
        )
