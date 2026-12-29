import copy
import functools
import math
import pickle
from pathlib import Path
from types import SimpleNamespace

import pytest

from JSSP import Solver
from JSSP.data import FJSData
from JSSP.genetic_algorithm import GASelectionEnum, GeneticAlgorithmAgent

MK01 = Path(__file__).parents[2] / 'data/fjs_data/Brandimarte/Brandimarte_Mk01.fjs'

NAMES = ['TOURNAMENT', 'FITNESS_PROPORTIONATE', 'RANDOM']


def select_last(population, selection_size):
    return population.pop()


class SelectLast:
    def __call__(self, population, selection_size):
        return population.pop()

    def __repr__(self):
        return '<SelectLast>'


@pytest.fixture(scope='module')
def instance():
    return FJSData(MK01)


@pytest.fixture
def population():
    return [SimpleNamespace(makespan=makespan) for makespan in (30, 10, 40, 20)]


def test_enum_has_three_members():
    assert [method.name for method in GASelectionEnum] == NAMES
    for name in NAMES:
        method = getattr(GASelectionEnum, name)
        assert isinstance(method, GASelectionEnum)
        assert GASelectionEnum[name] is method


@pytest.mark.parametrize('name', NAMES)
def test_member_is_callable(name, population):
    before = population[:]

    selected = getattr(GASelectionEnum, name)(population, 2)

    assert selected in before
    assert population == [solution for solution in before if solution is not selected]


def test_tournament_member_uses_selection_size(population):
    # a tournament between all solutions has only one possible winner
    assert GASelectionEnum.TOURNAMENT(population, len(population)).makespan == 10


@pytest.mark.parametrize('name', ['FITNESS_PROPORTIONATE', 'RANDOM'])
def test_selection_size_is_optional_where_it_is_not_used(name, population):
    getattr(GASelectionEnum, name)(population)

    assert len(population) == 3


def test_fitness_proportionate_selection_returns_a_solution_despite_rounding_errors():
    # for these makespans the sum of the fitness that sum() gives from Python 3.12 on is larger than the last partial sum
    population = [SimpleNamespace(makespan=makespan) for makespan in (131.2, 122.7, 286.3, 247.2, 255.7)]
    rng = SimpleNamespace(random=lambda: math.nextafter(1, 0))

    selected = GASelectionEnum.FITNESS_PROPORTIONATE(population, None, rng)

    assert selected.makespan == 255.7
    assert len(population) == 4


@pytest.mark.parametrize('name', NAMES)
def test_member_survives_pickle_and_copy(name):
    method = GASelectionEnum[name]

    for protocol in range(pickle.HIGHEST_PROTOCOL + 1):
        assert pickle.loads(pickle.dumps(method, protocol)) is method
    assert copy.deepcopy(method) is method


@pytest.mark.parametrize('name', NAMES)
def test_solver_accepts_member(name, instance, capsys):
    solver = Solver(instance)

    solver.genetic_algorithm_iter(
        1, population_size=10, selection_method_enum=GASelectionEnum[name], selection_size=3, verbose=True
    )

    assert solver.ga_agent.selection_method is GASelectionEnum[name]
    output = capsys.readouterr().out.splitlines()
    assert f'selection_method = {name}' in output
    # the size of the selection group only means something for a tournament
    assert ('selection_size = 3' in output) == (name == 'TOURNAMENT')


def test_agent_accepts_member(instance):
    population = [Solver(instance).solution_factory.get_solution() for _ in range(10)]

    agent = GeneticAlgorithmAgent(1, population, selection_method_enum=GASelectionEnum.RANDOM)

    assert agent.start() is agent.best_solution
    assert agent.selection_method is GASelectionEnum.RANDOM


@pytest.mark.parametrize(
    'method, reported_name',
    [
        (select_last, 'select_last'),
        (SelectLast(), '<SelectLast>'),
        (functools.partial(select_last), repr(functools.partial(select_last))),
    ],
    ids=['function', 'object', 'partial'],
)
def test_solver_accepts_own_selection_method(method, reported_name, instance, capsys):
    solver = Solver(instance)

    solver.genetic_algorithm_iter(1, population_size=10, selection_method_enum=method, selection_size=3, verbose=True)

    assert solver.ga_agent.selection_method is method
    assert f'selection_method = {reported_name}' in capsys.readouterr().out.splitlines()


@pytest.mark.parametrize(
    'method, reported_name',
    [
        (GASelectionEnum.TOURNAMENT, 'TOURNAMENT'),
        (select_last, 'select_last'),
        (SelectLast(), '&lt;SelectLast&gt;'),
    ],
    ids=['member', 'function', 'object'],
)
def test_benchmark_report_names_selection_method(method, reported_name, instance, tmp_path):
    solver = Solver(instance)
    solver.genetic_algorithm_iter(1, population_size=10, selection_method_enum=method, selection_size=3, benchmark=True)

    solver.output_benchmark_results(tmp_path, auto_open=False)

    assert f'selection method = {reported_name}<br>' in (tmp_path / 'index.html').read_text(encoding='utf-8')
