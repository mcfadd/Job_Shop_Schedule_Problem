"""SpreadsheetData refuses tables that do not describe a problem instance, and says which row is wrong."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from JSSP.data import SpreadsheetData
from JSSP.solution import Solution, SolutionFactory

EXAMPLE_DIR = Path(__file__).parents[2] / 'data' / 'setup_times_example'

ALL = '[0 1 2]'
JOB_TASK_COLUMNS = ['Job', 'Task', 'Sequence', 'Usable_Machines', 'Pieces']
JOB_TASKS = [
    [0, 0, 0, ALL, 30],
    [0, 1, 0, ALL, 40],
    [0, 2, 1, ALL, 50],
    [1, 0, 0, ALL, 60],
    [1, 1, 1, ALL, 70],
]
LABELS = ['0_0', '0_1', '0_2', '1_0', '1_1']


def replace(table, row, column, value):
    """Returns a copy of the job-tasks with another value in one cell."""
    table = [list(cells) for cells in table]
    table[row][JOB_TASK_COLUMNS.index(column)] = value
    return table


def machine_table(ids=(0, 1, 2), speeds=(10, 20, 40)):
    return pd.DataFrame({'Machine': ids, 'RunSpeed': speeds})


def setup_times(row_labels=LABELS, column_labels=LABELS, value=1):
    """A label column followed by one column per task."""
    table = pd.DataFrame(np.full((len(row_labels), len(column_labels)), value), columns=column_labels)
    table.insert(0, 'label', row_labels)
    return table


@pytest.fixture(params=['csv', 'DataFrame'])
def load(request, tmp_path):
    """
    Returns a function that reads the tables as DataFrames or by way of csv files.
    It has the name of each table and of its first row, as they are expected in an error message.
    """

    def read(job_tasks=JOB_TASKS, machines=None, matrix=None):
        tables = {
            'seq_dep_matrix': matrix,
            'machine_speeds': machine_table() if machines is None else machines,
            'job_tasks': pd.DataFrame(job_tasks, columns=JOB_TASK_COLUMNS),
        }
        if request.param == 'csv':
            for name, table in tables.items():
                if table is not None:
                    table.to_csv(tmp_path / f'{name}.csv', index=False)
                    tables[name] = tmp_path / f'{name}.csv'
        return SpreadsheetData(**tables)

    def row_name(table, position):
        if request.param == 'csv':
            return f'{tmp_path / table}.csv, row {position + 2}'  # the header is row 1
        return f'{table} DataFrame, row {position}'

    read.row_name = row_name
    read.table_name = lambda table: row_name(table, 0).rsplit(', row', 1)[0]
    return read


def test_valid_tables_load(load):
    data = load(matrix=setup_times())

    assert data.total_number_of_jobs == 2
    assert data.job_task_index_matrix.tolist() == [[0, 1, 2], [3, 4, -1]]
    assert data.machine_speeds.tolist() == [10, 20, 40]


@pytest.mark.parametrize(
    'job_tasks, position, problem',
    [
        # order and ids of the rows
        (JOB_TASKS[3:] + JOB_TASKS[:3], 0, 'expected Job 0, Task 0.'),
        ([[1 + job, *rest] for job, *rest in JOB_TASKS], 0, 'expected Job 0, Task 0.'),
        ([[job, 1 + task, *rest] for job, task, *rest in JOB_TASKS], 0, 'expected Job 0, Task 0.'),
        ([JOB_TASKS[i] for i in (0, 2, 1, 3, 4)], 1, 'expected Job 0, Task 1 or Job 1, Task 0'),
        ([JOB_TASKS[i] for i in (0, 3, 1, 4, 2)], 2, 'expected Job 1, Task 1 or Job 2, Task 0'),
        ([JOB_TASKS[i] for i in (0, 1, 1, 2, 3, 4)], 2, 'expected Job 0, Task 2 or Job 1, Task 0'),
        ([JOB_TASKS[i] for i in (0, 2, 3, 4)], 1, 'expected Job 0, Task 1 or Job 1, Task 0'),
        (JOB_TASKS[:3] + [[2, 0, 0, ALL, 60]], 3, 'expected Job 0, Task 3 or Job 1, Task 0'),
        # sequence numbers
        (replace(JOB_TASKS, 2, 'Sequence', 2), 2, 'Sequence is 2, but no task of the job has Sequence 1'),
        (replace(JOB_TASKS, 3, 'Sequence', 1), 3, 'Sequence is 1, but no task of the job has Sequence 0'),
        (replace(JOB_TASKS, 1, 'Sequence', -1), 1, 'Sequence is -1, expected 0 or higher'),
        # usable machines
        (replace(JOB_TASKS, 4, 'Usable_Machines', '[0 3]'), 4, 'Usable_Machines contains machine 3'),
        (replace(JOB_TASKS, 4, 'Usable_Machines', '[0 -1]'), 4, 'Usable_Machines contains machine -1'),
        (replace(JOB_TASKS, 4, 'Usable_Machines', '[]'), 4, 'expected at least one machine'),
        (replace(JOB_TASKS, 4, 'Usable_Machines', None), 4, 'expected a list of machine ids'),
        (replace(JOB_TASKS, 4, 'Usable_Machines', '[0 1 0]'), 4, 'expected every machine once'),
        # with more entries than machines the matrix of usable machines had no room for the last ones
        (replace(JOB_TASKS, 4, 'Usable_Machines', '[0 0 0 1 2]'), 4, 'expected every machine once'),
        # values that are not numbers, or that would be rounded
        (replace(JOB_TASKS, 1, 'Job', 0.5), 1, 'Job is 0.5, expected an integer'),
        (replace(JOB_TASKS, 1, 'Task', 'b'), 1, 'Task is b, expected an integer'),
        (replace(JOB_TASKS, 1, 'Sequence', None), 1, 'Sequence is nan, expected an integer'),
        (replace(JOB_TASKS, 1, 'Pieces', 'many'), 1, 'Pieces is many, expected an integer'),
        (replace(JOB_TASKS, 1, 'Pieces', 0.9), 1, 'Pieces is 0.9, expected an integer'),
        (replace(JOB_TASKS, 1, 'Pieces', -0.5), 1, 'Pieces is -0.5, expected an integer'),
        (replace(JOB_TASKS, 1, 'Pieces', np.inf), 1, 'Pieces is inf, expected an integer'),
        (replace(JOB_TASKS, 1, 'Pieces', -40), 1, 'Pieces is -40, expected a value that is not negative'),
    ],
)
def test_bad_job_task_row(job_tasks, position, problem, load):
    with pytest.raises(ValueError) as error:
        load(job_tasks)

    assert str(error.value).startswith(load.row_name('job_tasks', position) + ' (Job ')
    assert problem in str(error.value)


@pytest.mark.parametrize(
    'machines, position, problem',
    [
        (machine_table(ids=[1, 2, 3]), 2, 'Machine is 3, expected the ids of the 3 machines to be 0 to 2'),
        (machine_table(ids=[0, 1, -1]), 2, 'Machine is -1, expected the ids of the 3 machines to be 0 to 2'),
        (machine_table(ids=[0, 1, 1]), 2, 'Machine 1 is listed twice'),
        (machine_table(ids=[0, None, 1]), 1, 'Machine is nan, expected an integer'),
        (machine_table(speeds=[10, 0, 40]), 1, 'expected a finite number above 0'),
        (machine_table(speeds=[10, -20, 40]), 1, 'expected a finite number above 0'),
        (machine_table(speeds=[10, None, 40]), 1, 'expected a finite number above 0'),
        (machine_table(speeds=[10, np.inf, 40]), 1, 'expected a finite number above 0'),
        (machine_table(speeds=[10, 'fast', 40]), 1, 'RunSpeed is fast, expected a number'),
    ],
)
def test_bad_machine_row(machines, position, problem, load):
    with pytest.raises(ValueError) as error:
        load(machines=machines)

    assert str(error.value).startswith(load.row_name('machine_speeds', position) + ': ')
    assert problem in str(error.value)


@pytest.mark.parametrize(
    'matrix, problem',
    [
        (setup_times(LABELS[:4], LABELS[:4]), 'found 4 rows and 4 columns of setup times'),
        (setup_times([*LABELS, '1_2'], [*LABELS, '1_2']), 'found 6 rows and 6 columns of setup times'),
        (setup_times(LABELS[:4], LABELS), 'found 4 rows and 5 columns of setup times'),
        # without a label column the first column of setup times would be dropped
        (setup_times().drop(columns='label'), 'found 5 rows and 4 columns of setup times'),
        (
            setup_times(row_labels=['0_0', '1_0', '0_1', '0_2', '1_1']),
            'first column: found the label 1_0, expected 0_1',
        ),
        (setup_times(column_labels=['0_0', '0_1', '0_2', '1_1', '1_0']), 'header: found the label 1_1, expected 1_0'),
        (setup_times(row_labels=['0_0', '0_1', '0_2', 'x', '1_1']), 'first column: found the label x, expected 1_0'),
    ],
)
def test_bad_setup_time_matrix(matrix, problem, load):
    with pytest.raises(ValueError) as error:
        load(matrix=matrix)

    assert str(error.value).startswith(load.table_name('seq_dep_matrix'))
    assert problem in str(error.value)


def test_empty_setup_time(load):
    matrix = setup_times(value=1.0)
    matrix.loc[3, '0_2'] = None

    with pytest.raises(ValueError) as error:
        load(matrix=matrix)

    assert str(error.value).startswith(load.row_name('seq_dep_matrix', 3) + ': a setup time is empty')


@pytest.mark.parametrize('value', ['x', np.inf, 1.9, -0.5, -2, -10])
def test_setup_time_that_is_not_a_number_of_minutes(value, load):
    """Fractions were cut: 1.9 minutes became 1, and -0.5 became 0. Every negative number meant not allowed, like -1."""
    matrix = setup_times().astype({'0_2': object})
    matrix.loc[3, '0_2'] = value

    with pytest.raises(ValueError) as error:
        load(matrix=matrix)

    assert str(error.value).startswith(load.row_name('seq_dep_matrix', 3) + ': cannot read a setup time')
    assert str(error.value).endswith('expected whole minutes, or -1 if not allowed')


def test_whole_numbers_with_a_decimal_point(load):
    """pandas turns a column of integers into floats if one of its cells is empty."""
    matrix = setup_times(value=2.0)
    matrix.loc[0, '0_0'] = -1.0

    data = load(replace(JOB_TASKS, 1, 'Pieces', 40.0), matrix=matrix)

    assert data.sequence_dependency_matrix.dtype == np.intc
    assert data.sequence_dependency_matrix[0].tolist() == [-1, 2, 2, 2, 2]
    assert data.get_job(0).get_task(1).pieces == 40
    assert data.task_processing_times_matrix[1].tolist() == [4, 2, 1]


def test_missing_column():
    machines, job_tasks = machine_table(), pd.DataFrame(JOB_TASKS, columns=JOB_TASK_COLUMNS)

    for column in machines.columns:
        with pytest.raises(ValueError, match=f'machine_speeds DataFrame has no column {column}, found the columns '):
            SpreadsheetData(None, machines.drop(columns=column), job_tasks)
    for column in ('Job', 'Task', 'Sequence', 'Usable_Machines'):
        with pytest.raises(ValueError, match=f'job_tasks DataFrame has no column {column}, found the columns '):
            SpreadsheetData(None, machines, job_tasks.drop(columns=column))


def test_csv_file_with_another_delimiter(tmp_path):
    """Spreadsheet programs write semicolons in some languages."""
    machine_table().to_csv(tmp_path / 'machines.csv', index=False, sep=';')

    with pytest.raises(ValueError, match='has no column Machine, found the columns Machine;RunSpeed'):
        SpreadsheetData(None, tmp_path / 'machines.csv', pd.DataFrame(JOB_TASKS, columns=JOB_TASK_COLUMNS))


def test_empty_tables(load):
    with pytest.raises(ValueError, match='has no rows'):
        load(job_tasks=[])
    with pytest.raises(ValueError, match='has no rows'):
        load(machines=machine_table([], []))


def test_unsorted_example_instance():
    """Rows in another order than the setup times used to end in an IndexError, or in the wrong setup times."""
    job_tasks = pd.read_csv(EXAMPLE_DIR / 'jobTasks.csv').iloc[::-1]

    with pytest.raises(ValueError, match='job_tasks DataFrame, row 0 .*expected Job 0, Task 0'):
        SpreadsheetData(EXAMPLE_DIR / 'sequenceDependencyMatrix.csv', EXAMPLE_DIR / 'machineRunSpeed.csv', job_tasks)


def test_machines_can_be_in_any_order(load):
    data = load(machines=machine_table(ids=[2, 0, 1], speeds=[40, 10, 20]))

    assert data.machine_speeds.tolist() == [10, 20, 40]
    assert data.task_processing_times_matrix[0].tolist() == [3, 1.5, 0.75]


def test_labels_of_the_setup_times_are_optional(load):
    data = load(matrix=setup_times(row_labels=['a', 'b', 'c', 'd', 'e'], column_labels=['v', 'w', 'x', 'y', 'z']))

    assert data.sequence_dependency_matrix.shape == (5, 5)


def test_sequence_can_decrease_with_the_task_id(load):
    """Task ids are only names: swapping two of them gives another name to the same schedules."""
    data = load()
    renamed = replace(replace(replace(JOB_TASKS, 0, 'Sequence', 1), 2, 'Sequence', 0), 0, 'Pieces', 50)
    renamed_data = load(replace(renamed, 2, 'Pieces', 30))

    solution = SolutionFactory(renamed_data).get_solution()
    operations = np.array(solution.operation_2d_array)
    in_job_0 = operations[:, 0] == 0
    operations[in_job_0, 1] = np.array([2, 1, 0])[operations[in_job_0, 1]]

    assert Solution(data, operations).makespan == solution.makespan
