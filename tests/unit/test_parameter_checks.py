"""
Parameters of a search that make no sense are refused with a message that names them, before the search starts.
"""

import math
import pickle

import numpy as np
import pytest

from JSSP import FJSData, SolutionFactory, Solver, SpreadsheetData
from JSSP.data import Task
from JSSP.genetic_algorithm import GeneticAlgorithmAgent
from JSSP.tabu_search import TabuSearchAgent
from tests.util import fjs_data, setup_times_example


@pytest.fixture
def data():
    return FJSData(fjs_data / 'Brandimarte/Brandimarte_Mk01.fjs')


@pytest.mark.parametrize('value', [-1, -0.5, math.nan, np.float32('nan'), -math.inf], ids=repr)
@pytest.mark.parametrize(
    'method, name',
    [
        ('tabu_search_iter', 'iterations'),
        ('tabu_search_time', 'runtime'),
        ('genetic_algorithm_iter', 'iterations'),
        ('genetic_algorithm_time', 'runtime'),
    ],
)
def test_runtime_and_iterations(data, method, name, value):
    # with nan the genetic algorithm never ended
    with pytest.raises(ValueError, match=f'{name} must be 0 or more, not {value}'):
        getattr(Solver(data), method)(value)


@pytest.mark.parametrize('time_condition, name', [(False, 'iterations'), (True, 'runtime')])
def test_runtime_and_iterations_of_an_agent(data, time_condition, name):
    solution = SolutionFactory(data).get_solution()
    message = f'{name} must be 0 or more, not -1'
    with pytest.raises(ValueError, match=message):
        TabuSearchAgent(-1, time_condition, solution)
    with pytest.raises(ValueError, match=message):
        GeneticAlgorithmAgent(-1, [solution], time_condition)


@pytest.mark.parametrize('method', ['genetic_algorithm_iter', 'genetic_algorithm_time'])
def test_nothing_to_do_is_allowed(data, method):
    solver = Solver(data)
    solution = getattr(solver, method)(0, population_size=5)
    assert solution == min(solver.ga_agent.initial_population)


@pytest.mark.parametrize('value', [-0.1, 1.1, 2, -1, math.nan], ids=repr)
def test_mutation_probability(data, value):
    with pytest.raises(ValueError, match=rf'mutation_probability must be in range \[0, 1\], not {value}'):
        Solver(data).genetic_algorithm_iter(1, population_size=5, mutation_probability=value)


@pytest.mark.parametrize('value', [0, 1, 0.5, np.float32(1)], ids=repr)
def test_mutation_probability_in_range(data, value):
    Solver(data).genetic_algorithm_iter(1, population_size=5, mutation_probability=value)


@pytest.mark.parametrize('value', [0, -3])
@pytest.mark.parametrize('empty', [None, []], ids=['None', 'empty list'])
def test_no_process_and_no_population(data, value, empty):
    with pytest.raises(ValueError, match=f'num_processes must be at least 1, not {value}'):
        Solver(data).tabu_search_iter(1, num_processes=value, initial_solutions=empty)
    with pytest.raises(ValueError, match=f'population_size must be at least 1, not {value}'):
        Solver(data).genetic_algorithm_iter(1, population_size=value, population=empty)


def test_size_below_the_number_of_solutions_that_are_passed(data):
    population = SolutionFactory(data).get_n_solutions(4)
    solver = Solver(data)
    solver.genetic_algorithm_iter(1, population_size=0, population=population)
    assert solver.ga_agent.population_size == 4


def test_agent_without_a_population():
    with pytest.raises(ValueError, match='population must have at least one solution'):
        GeneticAlgorithmAgent(1, [])


BROKEN_FILES = {
    'empty.csv': b'',
    'utf-16.csv': 'Machine,RunSpeed\n0,10\n'.encode('utf-16'),
    'quote.csv': b'Machine,RunSpeed\n0,"10\n',
    'text.xlsx': b'Machine,RunSpeed\n0,10\n',
}


@pytest.mark.parametrize('name', BROKEN_FILES)
def test_file_that_cannot_be_read(tmp_path, name):
    path = tmp_path / name
    path.write_bytes(BROKEN_FILES[name])

    with pytest.raises(ValueError) as error:
        SpreadsheetData(None, path, setup_times_example / 'jobTasks.csv')

    assert str(error.value).startswith(f'{path} cannot be read: ')


def test_file_that_does_not_exist(tmp_path):
    with pytest.raises(FileNotFoundError, match=r'missing\.csv'):
        SpreadsheetData(None, tmp_path / 'missing.csv', setup_times_example / 'jobTasks.csv')


def test_task_that_was_pickled_by_an_older_version():
    task = Task(0, 1, 2, [0, 1], 5)
    # what the state of a Task was up to version 2.2.0
    del task.__dict__['_processing_times']

    task = pickle.loads(pickle.dumps(task))

    assert task.processing_times is None
    assert task == Task(0, 1, 2, [0, 1], 5)
