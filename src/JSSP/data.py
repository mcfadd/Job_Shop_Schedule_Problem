import re
import warnings
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable, Sequence
from functools import cached_property
from pathlib import Path
from typing import Any, TypeAlias, TypeVar

import numpy as np
import pandas as pd

from ._deprecation import HasDeprecatedGetters, deprecated_getter
from ._types import AnyInt, FloatArray, IntcArray, StrPath
from .exception import UnsupportedFileTypeException

_T = TypeVar('_T')

# usable machines of an operation of a .fjs file, zero indexed, and the processing times on them in the same order
_FjsOperation: TypeAlias = tuple[list[int], list[int]]


class Task(HasDeprecatedGetters):
    """
    Task ADT.

    :type job_id: int
    :param job_id: job ID of this Task

    :type task_id: int
    :param task_id: task ID of this Task

    :type sequence: int
    :param sequence: sequence number of this Task

    :type usable_machines: 1d nparray
    :param usable_machines: usable machines that this Task can be processed on

    :type pieces: int
    :param pieces: number of pieces this Task has, -1 if the instance gives processing times instead

    :type processing_times: [float]
    :param processing_times: minutes on each of the usable machines, in the same order,
        or None if they follow from the number of pieces and the machine speeds
    """

    def __init__(
        self,
        job_id: int,
        task_id: int,
        sequence: int,
        usable_machines: Sequence[int] | IntcArray,
        pieces: int,
        processing_times: Sequence[float] | None = None,
    ) -> None:
        """
        Initializes an instance of Task.

        See help(_Task)
        """
        self._job_id = job_id
        self._task_id = task_id
        self._sequence = sequence
        self._usable_machines = usable_machines
        self._pieces = pieces
        self._processing_times = processing_times

    @property
    def job_id(self) -> int:
        """ID of the job that this Task belongs to."""
        return self._job_id

    @property
    def task_id(self) -> int:
        """ID of this Task within its job."""
        return self._task_id

    @property
    def sequence(self) -> int:
        """Sequence number of this Task, a job runs its tasks in the order of these numbers."""
        return self._sequence

    @property
    def usable_machines(self) -> Sequence[int] | IntcArray:
        """IDs of the machines that this Task can be processed on."""
        return self._usable_machines

    @property
    def pieces(self) -> int:
        """Number of pieces, -1 if the instance gives processing times instead."""
        return self._pieces

    @property
    def processing_times(self) -> Sequence[float] | None:
        """Minutes on each of the usable machines, in the same order, or None if they follow from the pieces."""
        return self._processing_times

    get_job_id = deprecated_getter(job_id)
    get_task_id = deprecated_getter(task_id)
    get_sequence = deprecated_getter(sequence)
    get_usable_machines = deprecated_getter(usable_machines)
    get_pieces = deprecated_getter(pieces)

    def __eq__(self, other: Any) -> bool:
        return (
            self._job_id == other.job_id
            and self._task_id == other.task_id
            and self._sequence == other.sequence
            and np.array_equal(self._usable_machines, other.usable_machines)
        )  # note pieces and processing times are omitted

    def __str__(self) -> str:
        return f'[{self._job_id}, {self._task_id}, {self._sequence}, {self._usable_machines}, {self._pieces}]'


class Job(HasDeprecatedGetters):
    """
    Job ADT.

    :type job_id: int
    :param job_id: job ID of this Job
    """

    def __init__(self, job_id: int) -> None:
        """
        Initializes an instance of Job.

        See help(_Job)
        """
        self._job_id = job_id
        self._tasks: list[Task] = []
        self._max_sequence = 0

    @property
    def job_id(self) -> int:
        """ID of this Job."""
        return self._job_id

    @property
    def tasks(self) -> list[Task]:
        """List of the Tasks of this Job. A Task is at the position of its task ID."""
        return self._tasks

    @property
    def number_of_tasks(self) -> int:
        """Number of Tasks of this Job."""
        return len(self._tasks)

    @property
    def max_sequence(self) -> int:
        """Highest sequence number of the Tasks. It is not computed from tasks, so set it after adding a Task."""
        return self._max_sequence

    @max_sequence.setter
    def max_sequence(self, max_sequence: int) -> None:
        self._max_sequence = max_sequence

    def get_task(self, task_id: AnyInt) -> Task:
        """
        Gets the Task with task id = task_id.

        :type task_id: int
        :param task_id: id of the Task to get

        :rtype: Task
        :returns: Task with id = task_id
        """
        return self._tasks[task_id]

    get_job_id = deprecated_getter(job_id)
    get_tasks = deprecated_getter(tasks)
    get_number_of_tasks = deprecated_getter(number_of_tasks)
    get_max_sequence = deprecated_getter(max_sequence)

    def set_max_sequence(self, max_sequence: int) -> None:
        """Deprecated, assign to the property max_sequence."""
        warnings.warn(
            'Job.set_max_sequence() is deprecated, assign to the property max_sequence',
            DeprecationWarning,
            stacklevel=2,
        )
        self.max_sequence = max_sequence

    def __eq__(self, other: Any) -> bool:
        is_equal: bool = (
            self._job_id == other.job_id and self._max_sequence == other.max_sequence and self._tasks == other.tasks
        )
        return is_equal


class Data(ABC):
    """
    Base class for JSSP instance data.

    This class cannot be instantiated, use SpreadsheetData or FJSData.
    """

    @abstractmethod
    def __init__(self) -> None:
        # The subclass fills these in before anybody else sees them, so their types do not mention None.
        not_read_yet: Any = None

        self.sequence_dependency_matrix: IntcArray = not_read_yet
        '2d nparray of sequence dependency matrix'

        self.job_task_index_matrix: IntcArray = not_read_yet
        '2d nparray of (job, task): index mapping'

        self.usable_machines_matrix: IntcArray = not_read_yet
        '2d nparray of usable machines'

        self.task_processing_times_matrix: FloatArray = not_read_yet
        '2d nparray of task processing times on machines'

        self.machine_speeds: FloatArray | None = None
        '1d nparray of machine speeds'

        self.jobs: list[Job] = []
        'list of all Job instances'

        self.total_number_of_jobs = 0
        self.total_number_of_tasks = 0
        self.total_number_of_machines = 0
        self.max_tasks_for_a_job = 0

    @cached_property
    def _task_sequences(self) -> IntcArray:
        """1d nparray of the sequence number of every task, in the order of job_task_index_matrix."""
        task_sequences = np.empty(self.total_number_of_tasks, dtype=np.intc)
        for job in self.jobs:
            for task in job.tasks:
                task_sequences[self.job_task_index_matrix[task.job_id, task.task_id]] = task.sequence
        return task_sequences

    def get_setup_time(self, job1_id: AnyInt, job1_task_id: AnyInt, job2_id: AnyInt, job2_task_id: AnyInt) -> AnyInt:
        """
        Gets the setup time for scheduling (job1_id, job1_task_id) directly after (job2_id, job2_task_id) on a machine.

        In the sequence dependency matrix the row is the job-task being scheduled and the column is the job-task
        that ran on the machine before it, so job 1 is the row and job 2 is the column.

        :type job1_id: int
        :param job1_id: job id of the job-task being scheduled

        :type job1_task_id: int
        :param job1_task_id: task id of the job-task being scheduled

        :type job2_id: int
        :param job2_id: job id of the previous job-task on the machine, negative if there is none

        :type job2_task_id: int
        :param job2_task_id: task id of the previous job-task on the machine, negative if there is none

        :rtype: int
        :return: setup time in minutes
        """
        if min(job1_id, job1_task_id, job2_id, job2_task_id) < 0:
            return 0

        setup_time: AnyInt = self.sequence_dependency_matrix[
            self.job_task_index_matrix[job1_id, job1_task_id], self.job_task_index_matrix[job2_id, job2_task_id]
        ]
        return setup_time

    def get_runtime(self, job_id: AnyInt, task_id: AnyInt, machine: AnyInt) -> float:
        """
        Gets the run time for running (job_id, task_id) on machine.

        :type job_id: int
        :param job_id: job id

        :type task_id: int
        :param task_id: task id

        :type machine: int
        :param machine: id of machine

        :rtype: float
        :returns: run time
        """
        runtime: float = self.task_processing_times_matrix[self.job_task_index_matrix[job_id, task_id], machine]
        return runtime

    def get_job(self, job_id: AnyInt) -> Job:
        """
        Gets the Job with job id = job_id.

        :type job_id: int
        :param job_id: id of the Job to get

        :rtype: Job
        :returns: Job with id = job_id
        """
        return self.jobs[job_id]

    def __str__(self) -> str:
        result = (
            f'total jobs = {self.total_number_of_jobs}\n'
            f'total tasks = {self.total_number_of_tasks}\n'
            f'total machines = {self.total_number_of_machines}\n'
            f'max tasks for a job = {self.max_tasks_for_a_job}\n'
            f'tasks:\n'
            f'[jobId, taskId, sequence, usable_machines, pieces]\n'
        )

        for job in self.jobs:
            for task in job.tasks:
                result += str(task) + '\n'

        if self.sequence_dependency_matrix is not None:
            result += (
                f'sequence_dependency_matrix: {self.sequence_dependency_matrix.shape}\n\n'
                f'{self.sequence_dependency_matrix}\n\n'
            )

        if self.job_task_index_matrix is not None:
            result += (
                f'dependency_matrix_index_encoding: {self.job_task_index_matrix.shape}\n\n'
                f'{self.job_task_index_matrix}\n\n'
            )

        if self.usable_machines_matrix is not None:
            result += (
                f'usable_machines_matrix: {self.usable_machines_matrix.shape}\n\n{self.usable_machines_matrix}\n\n'
            )

        if self.task_processing_times_matrix is not None:
            result += (
                f'task_processing_times: {self.task_processing_times_matrix.shape}\n\n'
                f'{self.task_processing_times_matrix}\n\n'
            )

        if self.machine_speeds is not None:
            result += f'machine_speeds: {self.machine_speeds.shape}\n\n{self.machine_speeds}'

        return result

    @staticmethod
    def convert_fjs_to_csv(fjs_file: StrPath, output_dir: StrPath) -> None:
        """
        Converts a fjs file into three csv files, jobTasks.csv, machineRunSpeed.csv, and sequenceDependencyMatrix.csv,
        then it puts them in the output directory.

        The processing times go into the Processing_Times column of jobTasks.csv and the Pieces column is left empty,
        so SpreadsheetData reads the same problem instance from the csv files that FJSData reads from the fjs file.

        :type fjs_file: Path | str
        :param fjs_file: path to the fjs file containing a flexible job shop schedule problem instance

        :type output_dir: Path | str
        :param output_dir: path to the directory to place the csv files into

        :returns: None
        :raise: ValueError if the file breaks one of the rules of the format, see help(FJSData). Nothing is written then.
        """
        total_num_machines, jobs = _read_fjs(fjs_file)
        total_num_tasks = sum(len(tasks) for tasks in jobs)
        output_dir = Path(output_dir)

        if not output_dir.exists():
            output_dir.mkdir(parents=True)

        # create jobTasks.csv
        with open(output_dir / 'jobTasks.csv', 'w') as fout:
            fout.write('Job,Task,Sequence,Usable_Machines,Pieces,Processing_Times\n')
            for job_id, tasks in enumerate(jobs):
                for task_id, (machines, runtimes) in enumerate(tasks):
                    usable_machines = ' '.join(str(machine) for machine in machines)
                    processing_times = ' '.join(str(minutes) for minutes in runtimes)
                    # the tasks of a job run in the order of their ids
                    fout.write(f'{job_id},{task_id},{task_id},[{usable_machines}],,[{processing_times}]\n')

        # create machineRunSpeed.csv
        with open(output_dir / 'machineRunSpeed.csv', 'w') as fout:
            fout.write('Machine,RunSpeed\n')
            for i in range(total_num_machines):
                fout.write(f'{i},1\n')

        # create sequenceDependencyMatrix.csv
        with open(output_dir / 'sequenceDependencyMatrix.csv', 'w') as fout:
            line = '0,' * total_num_tasks + '0\n'
            for _ in range(total_num_tasks + 1):
                fout.write(line)


def _is_blank(cell: Any) -> bool:
    """
    Returns whether a cell of a data frame is empty, which includes a string of nothing but whitespace.
    """
    if isinstance(cell, str):
        return not cell.strip()
    return pd.api.types.is_scalar(cell) and pd.isna(cell)


def _to_int(value: Any) -> int:
    """
    Converts a number or a string to an int. Raises a ValueError instead of rounding.
    """
    if not float(value).is_integer():
        raise ValueError(f'{value} is not an integer')
    return int(float(value))


def _read_int(row: pd.Series, column: str, where: str) -> int:
    """
    Returns the integer in a column of a row. Raises a ValueError that names the row if there is none.
    """
    try:
        return _to_int(row[column])
    except (TypeError, ValueError) as e:
        raise ValueError(f'{where}: {column} is {row[column]}, expected an integer') from e


def _parse_list(cell: Any, convert: Callable[[Any], _T]) -> list[_T]:
    """
    Returns the numbers in a cell such as '[4 5]'. A cell of a DataFrame can also hold a list or a nparray.

    :type cell: str | list | nparray
    :param cell: cell to parse

    :type convert: function
    :param convert: function that converts an element of the list to a number

    :rtype: list
    :returns: list of numbers
    :raise: ValueError if the cell does not hold a list of numbers
    """
    if isinstance(cell, str):
        text = cell.strip()
        if not (text.startswith('[') and text.endswith(']')):
            raise ValueError('the list is not in square brackets')
        cell = text[1:-1].split()
    elif pd.api.types.is_scalar(cell):
        raise ValueError('not a list')

    return [convert(element) for element in cell]


def _load_table(
    source: StrPath | pd.DataFrame, parameter: str, columns: Iterable[str] = ()
) -> tuple[pd.DataFrame, str, int]:
    """
    Returns a data frame, and what to call it and its first row in an error message.

    :type source: Path | str | Dataframe
    :param source: path to a csv or xlsx file, or a Dataframe

    :type parameter: str
    :param parameter: name of the parameter that the source was passed as

    :type columns: iterable
    :param columns: names of the columns that the table has to have

    :rtype: (DataFrame, str, int)
    :returns: the data frame, its name and the number of its first row
    :raise: ValueError if the table is empty or a column is missing
    :raise: UnsupportedFileTypeException if the file is not a csv or xlsx file
    """
    if isinstance(source, pd.DataFrame):
        df, name, first_row = source, f'{parameter} DataFrame', 0  # rows are counted like DataFrame.iloc does
    else:
        path = Path(source)
        if path.suffix == '.csv':
            df = pd.read_csv(path)
        elif path.suffix == '.xlsx':
            df = pd.read_excel(path)
        else:
            raise UnsupportedFileTypeException(
                f'{parameter} is {source}, expected a .csv or .xlsx file, or a DataFrame'
            )
        name, first_row = str(source), 2  # rows are counted like a spreadsheet program does, the header is row 1

    if len(df) == 0:
        raise ValueError(f'{name} has no rows')
    for column in columns:
        if column not in df.columns:
            found = ', '.join(str(label) for label in df.columns)
            raise ValueError(f'{name} has no column {column}, found the columns {found}')
    return df, name, first_row


class SpreadsheetData(Data):
    """
    JSSP instance data class for spreadsheet data.

    The three tables are matched by position, so nothing is sorted on load. Input that breaks one of these rules
    raises a ValueError that names the table and the row:

    - the job-tasks are sorted by (job id, task id), and so are the rows and columns of the setup times
    - job ids, the task ids of a job, the sequence numbers of a job and machine ids start at 0 and have no gaps
    - every task has at least one usable machine, the machine table contains it, and it is listed once
    - run speeds are positive
    - pieces and setup times are whole numbers, which can be written as 2.0
    - setup times are not negative, except for -1, which means not allowed
    - there is one row and one column of setup times for each job-task

    :type seq_dep_matrix: Path | str | Dataframe
    :param seq_dep_matrix: path to the csv or xlsx file or a Dataframe containing the sequence dependency setup times

    :type machine_speeds: Path | str | Dataframe
    :param machine_speeds: path to the csv or xlsx file or a Dataframe containing all of the machine speeds

    :type job_tasks: Path | str | Dataframe
    :param job_tasks: path to the csv or xlsx file or a Dataframe containing all of the job-tasks

    :returns: None
    """

    def __init__(
        self,
        seq_dep_matrix: StrPath | pd.DataFrame | None,
        machine_speeds: StrPath | pd.DataFrame,
        job_tasks: StrPath | pd.DataFrame,
    ) -> None:
        """
        Initializes all of the static data from the csv files.

        See help(SpreadsheetData) for the rules that the input has to follow.

        :type seq_dep_matrix: Path | str | Dataframe
        :param seq_dep_matrix: path to the csv or xlsx file or a Dataframe containing the sequence dependency setup times.
        If this param is None, then it is assumed that all setup times are 0 minutes.

        :type machine_speeds: Path | str | Dataframe
        :param machine_speeds: path to the csv or xlsx file or a Dataframe containing all of the machine speeds

        :type job_tasks: Path | str | Dataframe
        :param job_tasks: path to the csv or xlsx file or a Dataframe containing all of the job-tasks

        :returns: None
        :raise: ValueError if the input breaks one of the rules
        :raise: UnsupportedFileTypeException if a file has another extension than .csv or .xlsx
        """
        super().__init__()
        self.machine_speeds: FloatArray
        self.seq_dep_matrix_df: pd.DataFrame | None

        # every table is checked against the ones before it
        self.machine_speeds_df, name, first_row = _load_table(machine_speeds, 'machine_speeds', ['Machine', 'RunSpeed'])
        self._read_machine_speeds_df(self.machine_speeds_df, name, first_row)

        self.job_tasks_df, name, first_row = _load_table(
            job_tasks, 'job_tasks', ['Job', 'Task', 'Sequence', 'Usable_Machines']
        )
        self._read_job_tasks_df(self.job_tasks_df, name, first_row)

        if seq_dep_matrix is not None:
            self.seq_dep_matrix_df, name, first_row = _load_table(seq_dep_matrix, 'seq_dep_matrix')
            self._read_sequence_dependency_matrix_df(self.seq_dep_matrix_df, name, first_row)
        else:
            self.seq_dep_matrix_df = None
            num_tasks = self.job_tasks_df.shape[0]
            self.sequence_dependency_matrix = np.zeros((num_tasks, num_tasks), dtype=np.intc)

        self.total_number_of_jobs = len(self.jobs)
        self.total_number_of_tasks = sum(len(job.tasks) for job in self.jobs)
        self.max_tasks_for_a_job = max(job.number_of_tasks for job in self.jobs)
        self.total_number_of_machines = self.machine_speeds.shape[0]

        self.job_task_index_matrix = np.full((self.total_number_of_jobs, self.max_tasks_for_a_job), -1, dtype=np.intc)
        self.usable_machines_matrix = np.empty(
            (self.total_number_of_tasks, self.total_number_of_machines), dtype=np.intc
        )
        self.task_processing_times_matrix = np.full(
            (self.total_number_of_tasks, self.total_number_of_machines), -1, dtype=np.float64
        )

        # process all job-tasks
        task_index = 0
        for job in self.jobs:
            for task in job.tasks:
                # create mapping of (job id, task id) to index
                self.job_task_index_matrix[job.job_id, task.task_id] = task_index

                # create row in usable_machines_matrix
                self.usable_machines_matrix[task_index] = np.resize(task.usable_machines, self.total_number_of_machines)

                # create row in task_processing_times
                machines = task.usable_machines
                if task.processing_times is None:
                    self.task_processing_times_matrix[task_index, machines] = (
                        task.pieces / self.machine_speeds[machines]
                    )
                else:
                    self.task_processing_times_matrix[task_index, machines] = task.processing_times

                task_index += 1

    @staticmethod
    def _read_task(row: pd.Series, where: str) -> Task:
        """
        Creates a Task from a row of the job-task data frame.

        :type row: Series
        :param row: row to read

        :type where: str
        :param where: name of the row for error messages

        :rtype: Task
        :returns: the Task
        :raise: ValueError if a value cannot be read
        """
        try:
            usable_machines = _parse_list(row['Usable_Machines'], _to_int)
        except (TypeError, ValueError) as e:
            raise ValueError(
                f'{where}: Usable_Machines is {row["Usable_Machines"]}, expected a list of machine ids like [4 5]'
            ) from e
        if not usable_machines:
            raise ValueError(f'{where}: Usable_Machines is empty, expected at least one machine')
        if len(set(usable_machines)) != len(usable_machines):
            # usable_machines_matrix has one column per machine: a longer list would be cut there, and the search
            # would never move the task to the machines at its end
            raise ValueError(f'{where}: Usable_Machines is {row["Usable_Machines"]}, expected every machine once')

        # the column is optional, and so is a value in it
        cell = row.get('Processing_Times')
        if _is_blank(cell):
            processing_times = None
        else:
            try:
                processing_times = _parse_list(cell, float)
            except (TypeError, ValueError) as e:
                raise ValueError(
                    f'{where}: Processing_Times is {cell}, expected a list of minutes like [12 7.5]'
                ) from e

            if len(processing_times) != len(usable_machines):
                raise ValueError(
                    f'{where}: Processing_Times has {len(processing_times)} values for '
                    f'{len(usable_machines)} Usable_Machines, expected one value per machine in the same order'
                )
            if not all(0 <= minutes < np.inf for minutes in processing_times):
                raise ValueError(f'{where}: Processing_Times is {cell}, expected finite values that are not negative')

        if not _is_blank(row.get('Pieces')):
            pieces = _read_int(row, 'Pieces', where)
        elif processing_times is not None:
            pieces = -1  # same as FJSData
        else:
            raise ValueError(f'{where}: Pieces and Processing_Times are both empty, expected a value in one of them')
        if processing_times is None and pieces < 0:
            raise ValueError(f'{where}: Pieces is {pieces}, expected a value that is not negative')

        return Task(
            _read_int(row, 'Job', where),
            _read_int(row, 'Task', where),
            _read_int(row, 'Sequence', where),
            np.array(usable_machines, dtype=np.intc),
            pieces,
            processing_times,
        )

    def _read_job_tasks_df(self, job_tasks_df: pd.DataFrame, name: str, first_row: int) -> None:
        """
        Populates self.jobs by reading the job_tasks_df data frame.

        :type job_tasks_df: DataFrame
        :param job_tasks_df: data frame that contains the job-task data

        :type name: str
        :param name: name of the table for error messages

        :type first_row: int
        :param first_row: number of the first row for error messages

        :returns: None
        """
        if 'Processing_Times' not in job_tasks_df.columns:
            # The column is optional, so nobody would notice that it was skipped for its spelling and Pieces was used.
            for column in job_tasks_df.columns:
                if re.sub(r'[\s_-]', '', str(column)).lower() == 'processingtimes':
                    raise ValueError(f'{name}: found the column {column!r}, expected Processing_Times')

        num_machines = len(self.machine_speeds)
        for row_number, (_, row) in enumerate(job_tasks_df.iterrows(), first_row):
            where = f'{name}, row {row_number} (Job {row["Job"]}, Task {row["Task"]})'
            task = self._read_task(row, where)
            job_id, task_id = task.job_id, task.task_id

            # Jobs and tasks are looked up by position, and so are their setup times. Sorting the rows here would
            # not help: nothing tells whether the setup times are in the order of the rows or in sorted order.
            if self.jobs:
                last_job_id, next_task_id = len(self.jobs) - 1, self.jobs[-1].number_of_tasks
                expected = [(last_job_id, next_task_id), (last_job_id + 1, 0)]
            else:
                expected = [(0, 0)]
            if (job_id, task_id) not in expected:
                expected_ids = ' or '.join(f'Job {job}, Task {task}' for job, task in expected)
                raise ValueError(
                    f'{where}: expected {expected_ids}. The rows have to be sorted by (Job, Task), job ids and '
                    'task ids start at 0 without gaps or duplicates, and the setup times have to be in the same order'
                )

            # create & append new job if this is its first task
            if task_id == 0:
                self.jobs.append(Job(job_id))

            for machine in task.usable_machines:
                if not 0 <= machine < num_machines:
                    raise ValueError(
                        f'{where}: Usable_Machines contains machine {machine}, '
                        f'expected machines from the machine table, which has 0 to {num_machines - 1}'
                    )

            # update job's max sequence number
            if task.sequence > self.get_job(job_id).max_sequence:
                self.get_job(job_id).max_sequence = task.sequence

            # append task to associated job.tasks list
            self.get_job(job_id).tasks.append(task)

        self._check_sequences(name, first_row)

    def _check_sequences(self, name: str, first_row: int) -> None:
        """
        Checks that the sequence numbers of every job start at 0 and have no gaps. They may be in any order:
        nothing relies on a task with a higher task id having a higher sequence number.

        :type name: str
        :param name: name of the table for error messages

        :type first_row: int
        :param first_row: number of the first row for error messages

        :returns: None
        :raise: ValueError if a sequence number is missing
        """
        row_number = first_row
        for job in self.jobs:
            sequences = {task.sequence for task in job.tasks}
            for task in job.tasks:
                sequence = task.sequence
                where = f'{name}, row {row_number} (Job {job.job_id}, Task {task.task_id})'
                if sequence < 0:
                    raise ValueError(f'{where}: Sequence is {sequence}, expected 0 or higher')
                if sequence > 0 and sequence - 1 not in sequences:
                    raise ValueError(
                        f'{where}: Sequence is {sequence}, but no task of the job has Sequence {sequence - 1}. '
                        'The sequence numbers of a job have to start at 0 and have no gaps'
                    )
                row_number += 1

    def _read_sequence_dependency_matrix_df(self, seq_dep_matrix_df: pd.DataFrame, name: str, first_row: int) -> None:
        """
        Populates self.sequence_dependency_matrix by reading the seq_dep_matrix_df data frame.

        :type seq_dep_matrix_df: DataFrame
        :param seq_dep_matrix_df: data frame that contains the sequence dependency matrix

        :type name: str
        :param name: name of the table for error messages

        :type first_row: int
        :param first_row: number of the first row for error messages

        :returns: None
        """
        job_tasks = [(job.job_id, task.task_id) for job in self.jobs for task in job.tasks]
        num_rows, num_columns = len(seq_dep_matrix_df), len(seq_dep_matrix_df.columns) - 1
        if (num_rows, num_columns) != (len(job_tasks), len(job_tasks)):
            raise ValueError(
                f'{name}: found {num_rows} rows and {num_columns} columns of setup times after the label column, '
                f'expected {len(job_tasks)} of each, one for each job-task'
            )
        self._check_setup_time_labels(seq_dep_matrix_df.iloc[:, 0], job_tasks, f'{name}, first column')
        self._check_setup_time_labels(seq_dep_matrix_df.columns[1:], job_tasks, f'{name}, header')

        rows_with_blanks = np.flatnonzero(seq_dep_matrix_df.iloc[:, 1:].isna().any(axis=1))
        if len(rows_with_blanks) > 0:
            row_number = first_row + int(rows_with_blanks[0])
            raise ValueError(f'{name}, row {row_number}: a setup time is empty, expected minutes, or -1 if not allowed')

        seq_dep_matrix_df = seq_dep_matrix_df.drop(seq_dep_matrix_df.columns[0], axis=1)  # drop first column
        tmp = []
        for row_number, (_, row) in enumerate(seq_dep_matrix_df.iterrows(), first_row):
            try:
                # numpy would cut a fraction, and a setup time of -0.5 would become 0
                setup_times = [_to_int(value) for value in row.tolist()]
                if min(setup_times) < -1:
                    raise ValueError(f'found {min(setup_times)}')
                tmp.append(np.array(setup_times, dtype=np.intc))
            except (OverflowError, TypeError, ValueError) as e:
                raise ValueError(
                    f'{name}, row {row_number}: cannot read a setup time ({e}), '
                    'expected whole minutes, or -1 if not allowed'
                ) from e

        self.sequence_dependency_matrix = np.array(tmp, dtype=np.intc)

    @staticmethod
    def _check_setup_time_labels(labels: Iterable[Any], job_tasks: list[tuple[int, int]], where: str) -> None:
        """
        Checks that the labels of the setup times are in the order of the job-tasks.

        The labels are optional. They are only checked if there is one in the form job_task, such as 0_1.

        :type labels: iterable
        :param labels: labels of the rows or of the columns

        :type job_tasks: [(int, int)]
        :param job_tasks: (job id, task id) of all job-tasks in the order of the job-task table

        :type where: str
        :param where: where the labels are, for error messages

        :returns: None
        :raise: ValueError if a label belongs to another job-task
        """
        labels = [str(label).strip() for label in labels]
        matches = [re.fullmatch(r'(\d+)_(\d+)', label) for label in labels]
        if not any(matches):
            return

        for label, match, (job_id, task_id) in zip(labels, matches, job_tasks, strict=True):
            if match is None or (int(match[1]), int(match[2])) != (job_id, task_id):
                raise ValueError(
                    f'{where}: found the label {label}, expected {job_id}_{task_id}. '
                    'The setup times have to be in the order of the job-tasks'
                )

    def _read_machine_speeds_df(self, machine_speeds_df: pd.DataFrame, name: str, first_row: int) -> None:
        """
        Populates self.machine_speeds by reading the machine_speeds_df data frame.

        :type machine_speeds_df: DataFrame
        :param machine_speeds_df: data frame that contains the machine run speeds

        :type name: str
        :param name: name of the table for error messages

        :type first_row: int
        :param first_row: number of the first row for error messages

        :returns: None
        """
        num_machines = len(machine_speeds_df)
        speeds = {}
        for row_number, (_, row) in enumerate(machine_speeds_df.iterrows(), first_row):
            where = f'{name}, row {row_number}'
            machine = _read_int(row, 'Machine', where)
            if not 0 <= machine < num_machines:
                raise ValueError(
                    f'{where}: Machine is {machine}, expected the ids of the {num_machines} machines '
                    f'to be 0 to {num_machines - 1}'
                )
            if machine in speeds:
                raise ValueError(f'{where}: Machine {machine} is listed twice, expected every machine once')

            try:
                speeds[machine] = float(row['RunSpeed'])
            except (TypeError, ValueError) as e:
                raise ValueError(f'{where}: RunSpeed is {row["RunSpeed"]}, expected a number') from e
            if not 0 < speeds[machine] < np.inf:
                raise ValueError(f'{where}: RunSpeed is {row["RunSpeed"]}, expected a finite number above 0')

        self.machine_speeds = np.array([speeds[machine] for machine in range(num_machines)], dtype=np.float64)


def _read_fjs_job(numbers: list[int], num_machines: int, where: str) -> list[_FjsOperation]:
    """
    Splits the numbers in a job line of a .fjs file into the operations of the job.

    :type numbers: [int]
    :param numbers: numbers in the line

    :type num_machines: int
    :param num_machines: number of machines in the instance

    :type where: str
    :param where: name of the line for error messages

    :rtype: [([int], [int])]
    :returns: for each operation its usable machines, zero indexed, and the processing times on them in the same order
    :raise: ValueError if the line does not describe a job
    """
    num_operations = numbers[0]
    if num_operations < 1:
        raise ValueError(f'{where}: the number of operations is {num_operations}, expected at least 1')

    operations = []
    i = 1
    # operations and machines are counted from 1 in the messages, like the file does
    for operation in range(1, num_operations + 1):
        if i == len(numbers):
            raise ValueError(
                f'{where}: the line ends before operation {operation}, '
                f'but its number of operations (the first number) is {num_operations}'
            )

        num_usable_machines = numbers[i]
        if num_usable_machines < 1:
            raise ValueError(
                f'{where}: the number of machines of operation {operation} is {num_usable_machines}, expected at least 1'
            )

        next_i = i + num_usable_machines * 2 + 1
        if next_i > len(numbers):
            raise ValueError(
                f'{where}: the line ends within operation {operation}, '
                f'expected a machine and a processing time for each of its machines ({num_usable_machines})'
            )

        # machines and processing times alternate
        machines, processing_times = numbers[i + 1 : next_i : 2], numbers[i + 2 : next_i : 2]
        for machine in machines:
            if not 1 <= machine <= num_machines:
                raise ValueError(
                    f'{where}: operation {operation} has machine {machine}, expected 1 to {num_machines}, '
                    f'the number of machines in the header is {num_machines}'
                )
            if machines.count(machine) > 1:
                raise ValueError(
                    f'{where}: operation {operation} has machine {machine} more than once, expected every machine once'
                )
        for minutes in processing_times:
            if minutes < 0:
                raise ValueError(
                    f'{where}: operation {operation} has the processing time {minutes}, expected 0 or higher'
                )

        operations.append(([machine - 1 for machine in machines], processing_times))
        i = next_i

    if i < len(numbers):
        raise ValueError(
            f'{where}: the line goes on after operation {num_operations}, '
            f'but its number of operations (the first number) is {num_operations}'
        )
    return operations


def _read_fjs(path: StrPath) -> tuple[int, list[list[_FjsOperation]]]:
    """
    Reads and checks a .fjs file.

    :type path: Path | str
    :param path: path to the file

    :rtype: (int, [[([int], [int])]])
    :returns: the number of machines, and the operations of each job as _read_fjs_job returns them
    :raise: ValueError that names the file and the line if the file breaks one of the rules of the format
    """

    def read_numbers(words: list[str], where: str) -> list[int]:
        numbers = []
        for word in words:
            try:
                numbers.append(int(word))
            except ValueError as e:
                raise ValueError(f'{where}: found {word!r}, expected an integer') from e
        return numbers

    # A character that cannot be decoded is not part of a number either, so read_numbers names its line. Some editors on
    # Windows put a byte order mark at the start of the file, which utf-8-sig skips.
    with open(path, encoding='utf-8-sig', errors='replace') as fin:
        # blank lines are skipped, but counted like an editor does
        lines = [(f'{path}, line {number}', line.split()) for number, line in enumerate(fin, 1) if line.strip()]
    if not lines:
        raise ValueError(f'{path} is empty')

    header, words = lines[0]
    if len(words) < 2:
        raise ValueError(f'{header}: found only {words[0]!r}, expected the number of jobs and the number of machines')
    # an average number of machines per operation may follow these two numbers
    num_jobs, num_machines = read_numbers(words[:2], header)
    if num_jobs < 1 or num_machines < 1:
        raise ValueError(
            f'{header}: the number of jobs is {num_jobs} and the number of machines is {num_machines}, '
            'expected at least 1 of each'
        )

    jobs: list[list[_FjsOperation]] = []
    for where, words in lines[1:]:
        if len(jobs) == num_jobs:
            raise ValueError(f'{where}: found another line, but the number of jobs in the header is {num_jobs}')
        jobs.append(_read_fjs_job(read_numbers(words, where), num_machines, where))
    if len(jobs) < num_jobs:
        raise ValueError(
            f'{header}: the number of jobs is {num_jobs}, but the number of lines with a job is {len(jobs)}'
        )
    return num_machines, jobs


class FJSData(Data):
    """
    JSSP instance data class for .fjs (Flexible Job Shop) data.

    A file that breaks one of these rules raises a ValueError that names the file and the line:

    - the first line has the number of jobs and the number of machines, more numbers in it are ignored
    - there is one line for each job, blank lines are skipped
    - the first number in the line of a job is its number of operations, and the line has that many of them
    - every operation has at least one machine, from 1 to the number of machines, and none of them twice
    - processing times are integers that are not negative

    :type input_file: Path | str
    :param input_file: path to the fjs file to read the data from

    :returns: None
    """

    def __init__(self, input_file: StrPath) -> None:
        """
        Initializes all of the static data from a fjs file.

        :type input_file: Path | str
        :param input_file: path to the fjs file to read the data from

        :returns: None
        :raise: ValueError if the file breaks one of the rules
        """
        super().__init__()
        self.fjs_file_path = Path(input_file)
        self.total_number_of_machines, jobs = _read_fjs(self.fjs_file_path)
        self.total_number_of_jobs = len(jobs)
        self.total_number_of_tasks = sum(len(tasks) for tasks in jobs)
        self.max_tasks_for_a_job = max(len(tasks) for tasks in jobs)

        # initialize matrices
        self.task_processing_times_matrix = np.full(
            (self.total_number_of_tasks, self.total_number_of_machines), -1, dtype=np.float64
        )
        self.sequence_dependency_matrix = np.zeros(
            (self.total_number_of_tasks, self.total_number_of_tasks), dtype=np.intc
        )
        self.usable_machines_matrix = np.empty(
            (self.total_number_of_tasks, self.total_number_of_machines), dtype=np.intc
        )
        self.job_task_index_matrix = np.full((self.total_number_of_jobs, self.max_tasks_for_a_job), -1, dtype=np.intc)

        task_index = 0
        for job_id, tasks in enumerate(jobs):
            job = Job(job_id)
            self.jobs.append(job)

            for task_id, (usable_machines, processing_times) in enumerate(tasks):
                # the tasks of a job run in the order of their ids
                job.tasks.append(Task(job_id, task_id, task_id, usable_machines, -1, processing_times))

                self.task_processing_times_matrix[task_index, usable_machines] = processing_times
                self.usable_machines_matrix[task_index] = np.resize(
                    np.array(usable_machines, dtype=np.intc), self.total_number_of_machines
                )
                self.job_task_index_matrix[job_id, task_id] = task_index
                task_index += 1

            job.max_sequence = len(tasks) - 1
