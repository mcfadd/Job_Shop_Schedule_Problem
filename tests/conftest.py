import numpy as np
import pytest

from JSSP import SolutionFactory, Solver, SpreadsheetData
from JSSP.genetic_algorithm import GeneticAlgorithmAgent
from JSSP.tabu_search import TabuSearchAgent
from tests.schedule_checker import read_csv_instance
from tests.util import setup_times_example

CSV_FILES = (
    setup_times_example / 'sequenceDependencyMatrix.csv',
    setup_times_example / 'machineRunSpeed.csv',
    setup_times_example / 'jobTasks.csv',
)


def _read_csv_data():
    return SpreadsheetData(*CSV_FILES)


@pytest.fixture(scope='session')
def csv_data():
    """
    The csv instance with setup times. All tests share one object, so a test must not modify it.
    """
    shared = _read_csv_data()
    yield shared

    unmodified = _read_csv_data()
    for matrix in (
        'sequence_dependency_matrix',
        'job_task_index_matrix',
        'usable_machines_matrix',
        'task_processing_times_matrix',
        'machine_speeds',
    ):
        np.testing.assert_array_equal(
            getattr(shared, matrix), getattr(unmodified, matrix), err_msg=f'a test modified csv_data.{matrix}'
        )
    assert shared.jobs == unmodified.jobs, 'a test modified csv_data.jobs'
    # the text also has the totals and the pieces of every task, which the comparison of two jobs leaves out
    assert str(shared) == str(unmodified), 'a test modified csv_data'


@pytest.fixture(scope='session')
def csv_data_solution_factory(csv_data):
    return SolutionFactory(csv_data)


@pytest.fixture(scope='session')
def csv_instance():
    """
    The instance of csv_data as the independent checker reads it, for the check functions in schedule_checker.py.
    """
    return read_csv_instance(*CSV_FILES)


@pytest.fixture
def benchmark_solver(csv_data, csv_data_solution_factory):
    """
    A Solver with benchmark results of both algorithms. The agents run here and not in worker processes.
    """
    solver = Solver(csv_data)
    solver.ts_agent_list = [
        TabuSearchAgent(
            2, False, csv_data_solution_factory.get_solution(), neighborhood_size=5, neighborhood_wait=1, benchmark=True
        )
        for _ in range(2)
    ]
    solver.ga_agent = GeneticAlgorithmAgent(2, csv_data_solution_factory.get_n_solutions(10), benchmark=True)
    for agent in [*solver.ts_agent_list, solver.ga_agent]:
        agent.start()
    return solver


@pytest.fixture
def infeasible_operations(csv_data_solution_factory):
    """
    An operation list that is infeasible by construction.

    It is a feasible one in which two tasks of the same job are swapped, where the second has a higher sequence
    number, i.e. it has to wait for the first. (Swapping two arbitrary rows leaves the solution feasible about once
    in 200 random solutions.)
    """
    operations = csv_data_solution_factory.get_solution().operation_2d_array.copy()
    first, later = next(
        (i, j)
        for i in range(operations.shape[0])
        for j in range(i + 1, operations.shape[0])
        if operations[i, 0] == operations[j, 0] and operations[i, 2] < operations[j, 2]
    )
    operations[[first, later]] = operations[[later, first]]
    return operations
