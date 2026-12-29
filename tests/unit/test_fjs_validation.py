"""FJSData and Data.convert_fjs_to_csv refuse .fjs files that break the format, and say which line is wrong."""

import numpy as np
import pytest

from JSSP.data import Data, FJSData, SpreadsheetData

MATRICES = (
    'sequence_dependency_matrix',
    'job_task_index_matrix',
    'usable_machines_matrix',
    'task_processing_times_matrix',
)


@pytest.fixture(params=['FJSData', 'convert_fjs_to_csv'])
def error_message(request, tmp_path):
    """Returns a function that reads a file with this content, and returns the message of the ValueError it causes."""

    def read(content):
        path = tmp_path / 'instance.fjs'
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
        with pytest.raises(ValueError) as error:
            if request.param == 'FJSData':
                FJSData(path)
            else:
                Data.convert_fjs_to_csv(path, tmp_path / 'csv')

        assert not (tmp_path / 'csv').exists(), 'a file that is refused must not leave csv files'
        assert str(error.value).startswith(str(path))
        return str(error.value).removeprefix(str(path))

    return read


@pytest.mark.parametrize(
    'job_line, problem',
    [
        # machines
        ('2 2 1 5 4 4 1 2 6', 'operation 1 has machine 4, expected 1 to 3'),
        ('2 2 1 5 3 4 1 0 6', 'operation 2 has machine 0, expected 1 to 3'),
        ('2 2 1 5 3 4 1 -1 6', 'operation 2 has machine -1, expected 1 to 3'),
        ('2 2 3 5 3 4 1 2 6', 'operation 1 has machine 3 more than once'),
        ('2 0 1 2 6', 'the number of machines of operation 1 is 0, expected at least 1'),
        ('2 1 2 6 -1', 'the number of machines of operation 2 is -1, expected at least 1'),
        # too short
        ('2 2 1 5 3 4 1 2', 'the line ends within operation 2, expected a machine and a processing time'),
        ('2 2 1 5 3 4 1', 'the line ends within operation 2, expected a machine and a processing time'),
        ('2 2 1 5 3 4', 'the line ends before operation 2, but its number of operations (the first number) is 2'),
        ('2', 'the line ends before operation 1, but its number of operations (the first number) is 2'),
        # too long
        ('2 2 1 5 3 4 1 2 6 1 1 1', 'the line goes on after operation 2, but its number of operations'),
        ('2 2 1 5 3 4 1 2 6 0', 'the line goes on after operation 2, but its number of operations'),
        ('1 2 1 5 3 4 1 2 6', 'the line goes on after operation 1, but its number of operations'),
        ('0', 'the number of operations is 0, expected at least 1'),
        ('-1 1 1 5', 'the number of operations is -1, expected at least 1'),
        # numbers
        ('2 2 1 5 3 -4 1 2 6', 'operation 1 has the processing time -4, expected 0 or higher'),
        ('2 2 1 5 3 4.5 1 2 6', "found '4.5', expected an integer"),
        ('2 2 1 5 3 4 1 2 6 # job', "found '#', expected an integer"),
        ('2,2,1,5,3,4,1,2,6', "found '2,2,1,5,3,4,1,2,6', expected an integer"),
    ],
)
def test_bad_job_line(job_line, problem, error_message):
    message = error_message(f'2 3 1.5\n1 1 3 7\n{job_line}\n')

    assert message.startswith(', line 3: ')
    assert problem in message


@pytest.mark.parametrize(
    'content, line, problem',
    [
        ('3 3\n1 1 3 7\n1 1 2 6\n', 1, 'the number of jobs is 3, but the number of lines with a job is 2'),
        ('1 3\n1 1 3 7\n1 1 2 6\n', 3, 'found another line, but the number of jobs in the header is 1'),
        ('2 3\n', 1, 'the number of jobs is 2, but the number of lines with a job is 0'),
        ('2\n1 1 3 7\n1 1 2 6\n', 1, "found only '2', expected the number of jobs and the number of machines"),
        ('0 3\n', 1, 'the number of jobs is 0 and the number of machines is 3, expected at least 1'),
        ('1 0\n1 1 1 7\n', 1, 'the number of jobs is 1 and the number of machines is 0, expected at least 1'),
        ('two 3\n1 1 3 7\n1 1 2 6\n', 1, "found 'two', expected an integer"),
        # there are no comments in the format
        ('# two jobs\n2 3\n1 1 3 7\n1 1 2 6\n', 1, "found '#', expected an integer"),
        ('2 3\n1 1 3 7\n1 1 2 6\n# the end\n', 4, 'found another line, but the number of jobs in the header is 2'),
        # a byte that is not a character in UTF-8, nor in the default encoding of Windows
        (b'2 3\n1 1 3 7\n1 1 2 \x81\n', 3, 'expected an integer'),
    ],
)
def test_bad_file(content, line, problem, error_message):
    message = error_message(content)

    assert message.startswith(f', line {line}: ')
    assert problem in message


@pytest.mark.parametrize('content', ['', ' \n\n'])
def test_empty_file(content, error_message):
    assert error_message(content) == ' is empty'


@pytest.mark.parametrize('newline', ['\n', '\r\n'])
def test_blank_lines_count_in_the_line_number(newline, error_message):
    message = error_message(newline.join(['', '2 3', '', ' \t', '1 1 3 7', '', '1 1 4 6', '']))

    assert message.startswith(', line 7: operation 1 has machine 4')


@pytest.mark.parametrize(
    'content',
    [
        '2 3 1.33\n2 2 1 5 3 0 1 2 6\n1 1 3 7\n',
        '2 3 1.33\n2 2 1 5 3 0 1 2 6\n1 1 3 7',
        '\r\n2\t3\r\n\r\n  2\t2\t1\t5\t3\t0\t1\t2\t6\t\r\n \t\r\n1   1 3 7  \r\n\r\n',
        '\ufeff2 3 1.33\n2 2 1 5 3 0 1 2 6\n1 1 3 7\n',
    ],
    ids=['plain', 'no newline at the end', 'tabs, blank lines and Windows line endings', 'byte order mark'],
)
def test_valid_file(content, tmp_path):
    path = tmp_path / 'instance.fjs'
    path.write_bytes(content.encode())
    data = FJSData(path)
    Data.convert_fjs_to_csv(path, tmp_path)
    csv_data = SpreadsheetData(
        tmp_path / 'sequenceDependencyMatrix.csv', tmp_path / 'machineRunSpeed.csv', tmp_path / 'jobTasks.csv'
    )

    assert data.total_number_of_jobs == 2
    assert data.total_number_of_tasks == 3
    assert data.total_number_of_machines == 3
    assert data.max_tasks_for_a_job == 2
    assert [job.max_sequence for job in data.jobs] == [1, 0]
    np.testing.assert_array_equal(data.task_processing_times_matrix, [[5, -1, 0], [-1, 6, -1], [-1, -1, 7]])
    np.testing.assert_array_equal(data.job_task_index_matrix, [[0, 1], [2, -1]])
    for matrix in MATRICES:
        np.testing.assert_array_equal(getattr(csv_data, matrix), getattr(data, matrix), err_msg=matrix)
