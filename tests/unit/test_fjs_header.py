"""The third number in the first line of a .fjs file, the average number of machines per operation, is optional."""

import numpy as np
import pytest

from JSSP.data import Data, FJSData, SpreadsheetData

# job 0: machine 1 or 3, then machine 2; job 1: machine 3
JOBS = '2 2 1 5 3 4 1 2 6\n1 1 3 7\n'
PROCESSING_TIMES = [[5, -1, 4], [-1, 6, -1], [-1, -1, 7]]


@pytest.fixture(params=['2 3', '2 3 1', '2 3 1.33', ' 2\t3  '])
def fjs_file(request, tmp_path):
    path = tmp_path / 'instance.fjs'
    path.write_text(f'{request.param}\n{JOBS}')
    return path


def test_fjs_data(fjs_file):
    data = FJSData(fjs_file)

    assert data.total_number_of_jobs == 2
    assert data.total_number_of_machines == 3
    np.testing.assert_array_equal(data.task_processing_times_matrix, PROCESSING_TIMES)


def test_convert_fjs_to_csv(fjs_file, tmp_path):
    Data.convert_fjs_to_csv(fjs_file, tmp_path)
    data = SpreadsheetData(
        tmp_path / 'sequenceDependencyMatrix.csv', tmp_path / 'machineRunSpeed.csv', tmp_path / 'jobTasks.csv'
    )

    assert data.total_number_of_machines == 3
    np.testing.assert_array_equal(data.task_processing_times_matrix, PROCESSING_TIMES)
