import itertools
import pickle

import numpy as np
import pandas as pd
import pytest

from JSSP import SpreadsheetData
from JSSP.exception import IncompleteSolutionException, InfeasibleSolutionException
from JSSP.solution import Solution


def test_solution_equality(csv_data, csv_data_solution_factory):
    solution_obj1 = csv_data_solution_factory.get_solution()
    solution_obj2 = Solution(csv_data, solution_obj1.operation_2d_array)

    assert solution_obj1 == solution_obj2


def test_solution_inequality(csv_data_solution_factory):
    solution_obj1 = csv_data_solution_factory.get_solution()
    solution_obj2 = csv_data_solution_factory.get_solution()

    assert solution_obj1 != solution_obj2


def test_solution_less_than(csv_data, csv_data_solution_factory):
    solution_obj1 = csv_data_solution_factory.get_solution()
    solution_obj2 = Solution(csv_data, solution_obj1.operation_2d_array)
    solution_obj2.makespan -= 1

    assert solution_obj2 < solution_obj1

    solution_obj2.makespan += 1
    solution_obj2.machine_makespans[0] -= 1

    assert solution_obj2 < solution_obj1


def test_solution_greater_than(csv_data, csv_data_solution_factory):
    solution_obj1 = csv_data_solution_factory.get_solution()
    solution_obj2 = Solution(csv_data, solution_obj1.operation_2d_array)
    solution_obj2.makespan -= 1

    assert solution_obj1 > solution_obj2

    solution_obj2.makespan += 1
    solution_obj2.machine_makespans[0] -= 1

    assert solution_obj1 > solution_obj2


def test_sorting_solutions(csv_data_solution_factory):
    lst = sorted(csv_data_solution_factory.get_n_solutions(50))
    for solution, next_solution in itertools.pairwise(lst):
        assert solution < next_solution


def test_solution_in_list(csv_data, csv_data_solution_factory):
    sol1 = csv_data_solution_factory.get_solution()
    sol2 = Solution(csv_data, sol1.operation_2d_array)
    lst = [sol1]
    assert sol2 in lst


def test_infeasible_solution(csv_data, infeasible_operations):
    with pytest.raises(InfeasibleSolutionException):
        Solution(csv_data, infeasible_operations)


def test_setup_time_that_is_not_allowed():
    """Task 1_0 must not run directly after 0_0 on the only machine, the other way round is fine."""
    data = SpreadsheetData(
        pd.DataFrame({'': ['0_0', '1_0'], '0_0': [-1, -1], '1_0': [5, -1]}),
        pd.DataFrame({'Machine': [0], 'RunSpeed': [10]}),
        pd.DataFrame({'Job': [0, 1], 'Task': 0, 'Sequence': 0, 'Usable_Machines': '[0]', 'Pieces': [100, 200]}),
    )

    assert Solution(data, np.array([[1, 0, 0, 0], [0, 0, 0, 0]], dtype=np.intc)).makespan == 20 + 5 + 10
    with pytest.raises(InfeasibleSolutionException):
        Solution(data, np.array([[0, 0, 0, 0], [1, 0, 0, 0]], dtype=np.intc))


def test_incomplete_solution(csv_data, csv_data_solution_factory):
    solution_obj = csv_data_solution_factory.get_solution()
    with pytest.raises(IncompleteSolutionException):
        Solution(csv_data, np.delete(solution_obj.operation_2d_array, 0, axis=0))


def test_pickle_to_file(csv_data_solution_factory, tmp_path):
    solution_obj = csv_data_solution_factory.get_solution()
    pickle_file = tmp_path / 'test_solution.pkl'
    with open(pickle_file, 'wb') as fout:
        pickle.dump(solution_obj, fout)

    assert pickle_file.exists()

    with open(pickle_file, 'rb') as fin:
        solution_obj_pickled = pickle.load(fin)

    assert solution_obj == solution_obj_pickled
