"""The optional Processing_Times column of jobTasks.csv and the .fjs to csv conversion that writes it."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from JSSP.data import Data, FJSData, SpreadsheetData

FJS_DIR = Path(__file__).parents[2] / 'data' / 'fjs_data'

MACHINES = pd.DataFrame({'Machine': [0, 1, 2], 'RunSpeed': [10, 20, 40]})


def job_tasks(**columns):
    """Two tasks of one job: the first runs on machines 0 and 2, the second on machine 1."""
    table = {'Job': [0, 0], 'Task': [0, 1], 'Sequence': [0, 1], 'Usable_Machines': ['[0 2]', '[1]']}
    return pd.DataFrame(table | columns)


def read(table, source, tmp_path):
    """Reads the table as a DataFrame or by way of a csv file."""
    if source == 'csv':
        table.to_csv(tmp_path / 'jobTasks.csv', index=False)
        table = tmp_path / 'jobTasks.csv'
    return SpreadsheetData(None, MACHINES, table)


@pytest.fixture(params=['csv', 'DataFrame'])
def source(request):
    return request.param


@pytest.mark.parametrize(
    'instance',
    [
        'Barnes/Barnes_mt10c1.fjs',
        'Brandimarte/Brandimarte_Mk01.fjs',
        'Dauzere/Dauzere_04a.fjs',
        'Hurink/Hurink_vdata_orb7.fjs',  # has a processing time of 0
    ],
)
def test_converted_instance_is_identical(instance, tmp_path):
    fjs_data = FJSData(FJS_DIR / instance)
    Data.convert_fjs_to_csv(FJS_DIR / instance, tmp_path)
    csv_data = SpreadsheetData(
        tmp_path / 'sequenceDependencyMatrix.csv', tmp_path / 'machineRunSpeed.csv', tmp_path / 'jobTasks.csv'
    )

    for matrix in (
        'task_processing_times_matrix',
        'usable_machines_matrix',
        'job_task_index_matrix',
        'sequence_dependency_matrix',
    ):
        expected, actual = getattr(fjs_data, matrix), getattr(csv_data, matrix)
        np.testing.assert_array_equal(actual, expected, err_msg=matrix)
        assert actual.dtype == expected.dtype

    assert csv_data.total_number_of_machines == fjs_data.total_number_of_machines
    assert csv_data.jobs == fjs_data.jobs
    for csv_job, fjs_job in zip(csv_data.jobs, fjs_data.jobs, strict=True):
        for csv_task, fjs_task in zip(csv_job.get_tasks(), fjs_job.get_tasks(), strict=True):
            assert csv_task.get_processing_times() == fjs_task.get_processing_times()
            assert csv_task.get_pieces() == fjs_task.get_pieces()


def test_processing_times_without_pieces(source, tmp_path):
    data = read(job_tasks(Processing_Times=['[5 4]', '[7.5]']), source, tmp_path)

    np.testing.assert_array_equal(data.task_processing_times_matrix, [[5, -1, 4], [-1, 7.5, -1]])


def test_processing_times_can_be_given_for_some_rows_only(source, tmp_path):
    data = read(job_tasks(Pieces=[None, 60], Processing_Times=['[5 4]', None]), source, tmp_path)

    np.testing.assert_array_equal(data.task_processing_times_matrix, [[5, -1, 4], [-1, 3, -1]])


def test_processing_times_win_over_pieces(source, tmp_path):
    data = read(job_tasks(Pieces=[80, 60], Processing_Times=['[5 4]', '  ']), source, tmp_path)

    np.testing.assert_array_equal(data.task_processing_times_matrix, [[5, -1, 4], [-1, 3, -1]])


def test_pieces_without_processing_times_column(source, tmp_path):
    data = read(job_tasks(Pieces=[80, 60]), source, tmp_path)

    np.testing.assert_array_equal(data.task_processing_times_matrix, [[8, -1, 2], [-1, 3, -1]])


def test_lists_in_a_data_frame():
    table = job_tasks(Usable_Machines=[[0, 2], np.array([1])], Processing_Times=[(5, 4), [7.5]])
    data = SpreadsheetData(None, MACHINES, table)

    np.testing.assert_array_equal(data.usable_machines_matrix, [[0, 2, 0], [1, 1, 1]])
    np.testing.assert_array_equal(data.task_processing_times_matrix, [[5, -1, 4], [-1, 7.5, -1]])


@pytest.mark.parametrize(
    'columns, problem',
    [
        ({'Processing_Times': ['[5 4]', '[7 8]']}, 'Processing_Times has 2 values for 1 Usable_Machines'),
        ({'Processing_Times': ['[5 4]', '[]']}, 'Processing_Times has 0 values for 1 Usable_Machines'),
        ({'Processing_Times': ['[5 4]', '7']}, 'expected a list of minutes'),
        ({'Processing_Times': ['[5 4]', '[x]']}, 'expected a list of minutes'),
        ({'Processing_Times': ['[5 4]', '[-1]']}, 'expected finite values that are not negative'),
        ({'Processing_Times': ['[5 4]', '[nan]']}, 'expected finite values that are not negative'),
        ({'Processing_Times': ['[5 4]', '[inf]']}, 'expected finite values that are not negative'),
        ({'Processing_Times': ['[5 4]', None]}, 'Pieces and Processing_Times are both empty'),
        ({'Processing_Times': ['[5 4]', None], 'Pieces': [80, None]}, 'Pieces and Processing_Times are both empty'),
        ({'Pieces': [80, None]}, 'Pieces and Processing_Times are both empty'),
        (
            {'Usable_Machines': ['[0 2]', '[1 1]'], 'Processing_Times': ['[5 4]', '[7 8]']},
            'expected every machine once',
        ),
        ({'Usable_Machines': ['[0 2]', '[]'], 'Pieces': [80, 60]}, 'expected at least one machine'),
        # without its brackets this list used to be read as [1]
        ({'Usable_Machines': ['[0 2]', '0 1 2'], 'Pieces': [80, 60]}, 'expected a list of machine ids'),
    ],
)
def test_bad_row_is_named(columns, problem, source, tmp_path):
    with pytest.raises(ValueError) as error:
        read(job_tasks(**columns), source, tmp_path)

    # the header is row 1 of a file, rows of a DataFrame are counted like iloc does
    row = f'{tmp_path / "jobTasks.csv"}, row 3' if source == 'csv' else 'job_tasks DataFrame, row 1'
    assert str(error.value).startswith(f'{row} (Job 0, Task 1): ')
    assert problem in str(error.value)


def test_neither_column_exists(source, tmp_path):
    with pytest.raises(ValueError, match='Pieces and Processing_Times are both empty'):
        read(job_tasks(), source, tmp_path)


@pytest.mark.parametrize('header', ['Processing_times', ' Processing_Times', 'Processing Times'])
def test_misspelled_header_is_not_ignored(header, source, tmp_path):
    """The column is optional: under another name it was skipped, and the times were computed from the pieces."""
    with pytest.raises(ValueError, match='expected Processing_Times'):
        read(job_tasks(Pieces=[80, 60], **{header: ['[5 4]', '[7]']}), source, tmp_path)


def test_fractional_machine_id_is_not_rounded():
    table = job_tasks(Usable_Machines=[[0, 2], [1.5]], Pieces=[80, 60])

    with pytest.raises(ValueError, match='expected a list of machine ids'):
        SpreadsheetData(None, MACHINES, table)
