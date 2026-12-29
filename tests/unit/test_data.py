import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from JSSP import data
from tests.util import all_fjs_instances, setup_times_example


def _assert_is_populated(instance_data):
    assert instance_data.sequence_dependency_matrix is not None
    assert instance_data.job_task_index_matrix is not None
    assert instance_data.usable_machines_matrix is not None
    assert instance_data.task_processing_times_matrix is not None

    assert instance_data.jobs != []
    assert instance_data.total_number_of_jobs is not None
    assert instance_data.total_number_of_tasks is not None
    assert instance_data.total_number_of_machines is not None
    assert instance_data.max_tasks_for_a_job is not None


@pytest.mark.parametrize('to_input', [Path, str, pd.read_csv], ids=['path', 'str', 'df'])
def test_create_spreadsheet_data(to_input):
    csv_data = data.SpreadsheetData(
        to_input(setup_times_example / 'sequenceDependencyMatrix.csv'),
        to_input(setup_times_example / 'machineRunSpeed.csv'),
        to_input(setup_times_example / 'jobTasks.csv'),
    )

    _assert_is_populated(csv_data)
    assert csv_data.machine_speeds is not None


def test_excel_files_give_the_same_instance_as_csv_files(csv_data, tmp_path):
    excel_files = []
    for name in ('sequenceDependencyMatrix', 'machineRunSpeed', 'jobTasks'):
        excel_files.append(tmp_path / f'{name}.xlsx')
        pd.read_csv(setup_times_example / f'{name}.csv').to_excel(excel_files[-1], index=False)

    excel_data = data.SpreadsheetData(*excel_files)

    assert excel_data.jobs == csv_data.jobs
    assert str(excel_data) == str(csv_data)
    np.testing.assert_array_equal(excel_data.sequence_dependency_matrix, csv_data.sequence_dependency_matrix)


def test_other_file_types_are_refused(tmp_path):
    with pytest.raises(UserWarning, match='expected a .csv or .xlsx file'):
        data.SpreadsheetData(None, tmp_path / 'machineRunSpeed.ods', tmp_path / 'jobTasks.ods')


def test_create_spreadsheet_data_no_seq_dep():
    machine_df = pd.read_csv(setup_times_example / 'machineRunSpeed.csv')
    jobs_df = pd.read_csv(setup_times_example / 'jobTasks.csv')

    csv_data = data.SpreadsheetData(None, machine_df, jobs_df)

    _assert_is_populated(csv_data)
    assert csv_data.machine_speeds is not None

    # without a matrix there are no setup times
    np.testing.assert_array_equal(
        csv_data.sequence_dependency_matrix,
        np.zeros((csv_data.total_number_of_tasks, csv_data.total_number_of_tasks), dtype=np.intc),
    )


@pytest.mark.parametrize('fjs_instance', all_fjs_instances)
def test_create_fjs_data(fjs_instance):
    fjs_data = data.FJSData(fjs_instance)

    assert fjs_data.fjs_file_path is not None
    _assert_is_populated(fjs_data)


def test_attempt_create_base_class_data():
    with pytest.raises(TypeError):
        data.Data()


@pytest.mark.parametrize('fjs_instance', all_fjs_instances)
def test_converting_fjs_instances(fjs_instance, tmp_path):
    fjs_data = data.FJSData(fjs_instance)

    data.Data.convert_fjs_to_csv(fjs_instance, tmp_path)

    # read in converted csv file
    csv_data = data.SpreadsheetData(
        tmp_path / 'sequenceDependencyMatrix.csv', tmp_path / 'machineRunSpeed.csv', tmp_path / 'jobTasks.csv'
    )

    # make sure the data is the same
    np.testing.assert_array_equal(fjs_data.sequence_dependency_matrix, csv_data.sequence_dependency_matrix)
    np.testing.assert_array_equal(fjs_data.job_task_index_matrix, csv_data.job_task_index_matrix)
    np.testing.assert_array_equal(fjs_data.usable_machines_matrix, csv_data.usable_machines_matrix)
    np.testing.assert_array_equal(fjs_data.task_processing_times_matrix, csv_data.task_processing_times_matrix)

    assert fjs_data.jobs == csv_data.jobs
    assert fjs_data.total_number_of_jobs == csv_data.total_number_of_jobs
    assert fjs_data.total_number_of_tasks == csv_data.total_number_of_tasks
    assert fjs_data.total_number_of_machines == csv_data.total_number_of_machines
    assert fjs_data.max_tasks_for_a_job == csv_data.max_tasks_for_a_job

    shutil.rmtree(tmp_path)  # fails on Windows if the package left a file open


def test_converting_makes_the_output_folder(tmp_path):
    output_dir = tmp_path / 'converted' / 'instance'

    data.Data.convert_fjs_to_csv(all_fjs_instances[0].values[0], output_dir)

    assert {path.name for path in output_dir.iterdir()} == {
        'jobTasks.csv',
        'machineRunSpeed.csv',
        'sequenceDependencyMatrix.csv',
    }
