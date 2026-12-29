import datetime
from collections.abc import Container, Iterable, Iterator, Sequence
from typing import Any, Self

import numpy as np
import numpy.typing as npt
import plotly.graph_objects as go

from .._types import AnyInt, FloatArray, IncludePlotlyjs, IntcArray, StrPath
from ..data import Data
from ..exception import IncompleteSolutionException, InfeasibleSolutionException
from ._makespan import compute_machine_makespans_and_makespan
from ._schedule_creator import create_gantt_chart, create_schedule_xlsx_file, make_gantt_chart_figure

_ONE_DAY = datetime.timedelta(days=1)

# type of the operations, the one that the compiled code takes
_INTC = np.dtype(np.intc)


class Operation:
    """
    An operation of a schedule with its calendar times.

    The setup starts at setup_start_time and ends at setup_end_time, which is also when the run starts.
    The run ends at runtime_end_time. setup and runtime are in minutes. wait is the time in minutes that the machine
    is idle before the setup starts, which includes the time outside the working hours.
    """

    def __init__(
        self,
        job_id: AnyInt,
        task_id: AnyInt,
        machine: AnyInt,
        wait: float,
        setup: float,
        runtime: float,
        start_time: datetime.datetime,
    ) -> None:
        self.job_id = job_id
        self.task_id = task_id
        self.machine = machine
        self.wait = wait
        self.setup = setup
        self.runtime = runtime
        self.setup_start_time = start_time
        self.setup_end_time = self.setup_start_time + datetime.timedelta(minutes=setup)
        self.runtime_end_time = self.setup_end_time + datetime.timedelta(minutes=runtime)

    def __repr__(self) -> str:
        return (
            f'job_id={self.job_id}, task_id={self.task_id}, machine={self.machine}, '
            f'wait={self.wait}, setup={self.setup}, runtime={self.runtime}\n'
        )


def _get_start_within_working_hours(
    earliest_start: datetime.datetime,
    duration: datetime.timedelta,
    first_day_start: datetime.datetime,
    day_length: datetime.timedelta,
) -> datetime.datetime:
    """
    Gets the time at which an operation that is not interrupted can start.

    :type earliest_start: datetime.datetime
    :param earliest_start: time from which on the machine is free and the job is ready

    :type duration: datetime.timedelta
    :param duration: setup time plus run time of the operation

    :type first_day_start: datetime.datetime
    :param first_day_start: start of the first working day of the schedule

    :type day_length: datetime.timedelta
    :param day_length: length of a working day

    :rtype: datetime.datetime
    :returns: earliest_start if the operation fits into what is left of that working day or if it is the start of a
        working day, else the start of the next working day
    """
    # a working day belongs to the date it starts on, so this also holds for a shift that ends after midnight
    time_since_day_start = (earliest_start - first_day_start) % _ONE_DAY
    if not time_since_day_start or time_since_day_start + duration <= day_length:
        return earliest_start
    return earliest_start - time_since_day_start + _ONE_DAY


class Solution:
    """
    Solution class which is composed of a 2d nparray of operations where
    an operation is a 1d nparray in the form [job_id, task_id, sequence, machine],
    a 1d nparray memory view of machine makespan times,
    and the makespan time.

    Two Solutions are equal if their operations are: the same rows in the same order. Equal Solutions have the same
    hash, so Solutions can be put in a set and used as keys of a dict. For that the operations of a Solution do not
    change after it is made: operation_2d_array is a copy of the array that was handed over, and it is read-only.
    To get another schedule make another Solution, e.g. from ``solution.operation_2d_array.copy()``.

    :type data: Data
    :param data: JSSP instance data

    :type operation_2d_array: nparray
    :param operation_2d_array: 2d nparray of operations
    """

    data: Data
    'JSSP instance data'

    makespan: float
    'largest of the machine makespans, in minutes'

    machine_makespans: Sequence[float] | FloatArray
    'end of the last operation on each machine in minutes, a memory view until the Solution is pickled'

    _operation_2d_array: IntcArray
    _hash: int | None

    def __init__(self, data: Data, operation_2d_array: IntcArray) -> None:
        """
        Initializes an instance of Solution.

        First it checks if the operation_2d_array parameter is feasible,
        then it computes the nparray of machine makespan times and the makespan time of the Solution.

        A feasible solution has every operation of the data exactly once, each with the sequence number of its task and
        on a machine that can run it, the operations of a job in the order of their sequence numbers, and no operation
        directly after one on its machine that the setup times do not allow.

        :raise: InfeasibleSolutionException if solution is infeasible
        :raise: ValueError if an operation has fewer than 4 numbers
        :raise: IncompleteSolutionException if solution is incomplete, i.e. it has another number of operations than
            the data

        See help(Solution)
        """
        if operation_2d_array.shape[0] != data.total_number_of_tasks:
            raise IncompleteSolutionException(
                f'Incomplete Solution of size {operation_2d_array.shape[0]}. Should be {data.total_number_of_tasks}'
            )

        self.machine_makespans, self.makespan = compute_machine_makespans_and_makespan(
            operation_2d_array,
            data.task_processing_times_matrix,
            data.sequence_dependency_matrix,
            data.job_task_index_matrix,
        )
        self._check_sequence_numbers(data, operation_2d_array)
        self.operation_2d_array = operation_2d_array
        self.data = data

    @staticmethod
    def _check_sequence_numbers(data: Data, operation_2d_array: IntcArray) -> None:
        """
        Checks that the operations have the sequence numbers of their tasks.

        The makespan is computed from the numbers in the operations, so with other ones it belongs to another instance.
        The searches do not need this check, because they take the operations of a Solution apart and put them together.

        :param data: JSSP instance data
        :param operation_2d_array: operations whose jobs and tasks exist
        :raise: InfeasibleSolutionException if a sequence number is wrong
        """
        job_ids, task_ids, sequences = np.asarray(operation_2d_array)[:, :3].T
        expected = data._task_sequences[data.job_task_index_matrix[job_ids, task_ids]]
        wrong_rows = np.flatnonzero(sequences != expected)
        if len(wrong_rows) > 0:
            row = wrong_rows[0]
            raise InfeasibleSolutionException(
                f'Job {job_ids[row]} task {task_ids[row]} has the sequence number {sequences[row]} in the operation, '
                f'but {expected[row]} in the data (row {row})'
            )

    @classmethod
    def _from_schedule(
        cls, data: Data, operation_2d_array: IntcArray, machine_makespans: Sequence[float] | FloatArray, makespan: float
    ) -> Self:
        """
        Makes a Solution from parts that the caller has computed and checked, for the search algorithms.

        :type data: Data
        :param data: JSSP instance data

        :type operation_2d_array: nparray
        :param operation_2d_array: feasible operations, a read-only array that nothing else will change

        :type machine_makespans: nparray
        :param machine_makespans: memory view of the makespans that compute_machine_makespans gives for the operations

        :type makespan: float
        :param makespan: largest of the machine makespans

        :rtype: Solution
        :returns: the same Solution that cls(data, operation_2d_array) makes
        """
        solution = cls.__new__(cls)
        solution._operation_2d_array = operation_2d_array
        solution._hash = None
        solution.machine_makespans = machine_makespans
        solution.makespan = makespan
        solution.data = data
        return solution

    @property
    def operation_2d_array(self) -> IntcArray:
        """
        The operations of this Solution in scheduling order, a read-only 2d nparray with one row
        [job_id, task_id, sequence, machine] per operation.

        Assigning another array is possible, as it always was, but it does not compute the makespan again. The Solution
        keeps a read-only copy of that array too.
        """
        return self._operation_2d_array

    @operation_2d_array.setter
    def operation_2d_array(self, operation_2d_array: npt.NDArray[np.integer]) -> None:
        if operation_2d_array.dtype != _INTC:
            # The same numbers in another type have other bytes, and equal Solutions would have different hashes.
            operation_2d_array = operation_2d_array.astype(_INTC, casting='same_kind')

        if operation_2d_array.flags.writeable or operation_2d_array.base is not None:
            # Whoever handed the array over can still change it, also if it is a read-only view of an array of theirs.
            operation_2d_array = operation_2d_array.copy()
            operation_2d_array.setflags(write=False)

        self._operation_2d_array = operation_2d_array  # type: ignore[assignment]  # by now it has the type _INTC
        self._hash = None

    def __eq__(self, other_solution: object) -> bool:
        if not isinstance(other_solution, Solution):
            return NotImplemented

        operations = self._operation_2d_array
        other_operations = other_solution._operation_2d_array
        if operations is other_operations:
            return True
        # equal solutions have equal hashes, and a search compares solutions that it has hashed before
        if self._hash is not None and other_solution._hash is not None and self._hash != other_solution._hash:
            return False
        if operations.dtype is other_operations.dtype:
            # much faster than numpy for arrays of this size
            return operations.shape == other_operations.shape and operations.tobytes() == other_operations.tobytes()
        return np.array_equal(operations, other_operations)

    def __ne__(self, other_solution: object) -> bool:
        return not self == other_solution

    def __hash__(self) -> int:
        # Of the operations only, as __eq__ compares nothing else. They are read-only, so the hash is computed once.
        if self._hash is None:
            self._hash = hash(self._operation_2d_array.tobytes())
        return self._hash

    def __lt__(self, other_solution: 'Solution') -> bool:
        """
        Returns true if self is "better" than other_solution.
        Better is defined as having a lower makespan or machine_makespans if the makespans are equal.

        :type other_solution: Solution
        :param other_solution: solution to compare

        :rtype: bool
        :returns: true if self is "better" than other_solution
        """
        if self.makespan < other_solution.makespan:
            return True
        elif self.makespan > other_solution.makespan:
            return False
        else:
            self_machine_makespans_sorted = sorted(list(self.machine_makespans), reverse=True)
            other_machine_makespans_sorted = sorted(list(other_solution.machine_makespans), reverse=True)
            for i in range(len(self_machine_makespans_sorted)):
                if self_machine_makespans_sorted[i] < other_machine_makespans_sorted[i]:
                    return True
                elif self_machine_makespans_sorted[i] > other_machine_makespans_sorted[i]:
                    return False

        return False

    def __le__(self, other_solution: 'Solution') -> bool:
        return not self > other_solution

    def __gt__(self, other_solution: 'Solution') -> bool:
        """
        Returns true if self is "worse" than other_solution.
        Worse is defined as having a greater makespan or machine_makespans if the makespans are equal.

        :type other_solution: Solution
        :param other_solution: solution to compare

        :rtype: bool
        :returns: true if self is "worse" than other_solution
        """
        if self.makespan > other_solution.makespan:
            return True
        elif self.makespan < other_solution.makespan:
            return False
        else:
            self_machine_makespans_sorted = sorted(list(self.machine_makespans), reverse=True)
            other_machine_makespans_sorted = sorted(list(other_solution.machine_makespans), reverse=True)
            for i in range(len(self_machine_makespans_sorted)):
                if self_machine_makespans_sorted[i] > other_machine_makespans_sorted[i]:
                    return True
                elif self_machine_makespans_sorted[i] < other_machine_makespans_sorted[i]:
                    return False

        return False

    def __ge__(self, other_solution: 'Solution') -> bool:
        return not self < other_solution

    def __str__(self) -> str:
        return (
            f'makespan = {self.makespan}\n'
            f'machine_makespans = {list(self.machine_makespans)}\n'
            f'operation_list =\n'
            f'{self.operation_2d_array}'
        )

    def __getstate__(self) -> dict[str, Any]:
        self.machine_makespans = np.asarray(self.machine_makespans)  # need to convert memory view to np array
        return {
            'operation_2d_array': self.operation_2d_array,
            'machine_makespans': self.machine_makespans,
            'makespan': self.makespan,
            'data': self.data,
        }

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.operation_2d_array = state['operation_2d_array']
        self.machine_makespans = state['machine_makespans']
        self.makespan = state['makespan']
        self.data = state['data']

    def create_schedule_xlsx_file(
        self,
        output_path: StrPath,
        start_date: datetime.date | None = None,
        start_time: datetime.time = datetime.time(hour=8, minute=0),
        end_time: datetime.time = datetime.time(hour=20, minute=0),
        continuous: bool = False,
    ) -> None:
        """
        Creates an excel file that contains the schedule for each machine of this Solution.

        See get_operation_list_for_machine for how operations are placed within the working hours.

        :type output_path: Path | str
        :param output_path: path to the excel file to create

        :type start_date: datetime.date
        :param start_date: date to start the schedule from, defaults to today

        :type start_time: datetime.time
        :param start_time: start time of the work day

        :type end_time: datetime.time
        :param end_time: end time of the work day, on the next day if it is earlier than start_time

        :type continuous: bool
        :param continuous: if true work goes on around the clock from start_time of the first day, end_time is not used

        :returns: None
        """
        create_schedule_xlsx_file(
            self, output_path, start_date=start_date, start_time=start_time, end_time=end_time, continuous=continuous
        )

    def create_gantt_chart_figure(
        self,
        title: str = 'Gantt Chart',
        start_date: datetime.date | None = None,
        start_time: datetime.time = datetime.time(hour=8, minute=0),
        end_time: datetime.time = datetime.time(hour=20, minute=0),
        continuous: bool = False,
        highlight_jobs: Iterable[AnyInt] | None = None,
    ) -> go.Figure:
        """
        Creates a gantt chart of this Solution as a plotly figure, without showing or saving it.

        Use it to change how the chart looks, or to export it with the methods of plotly:

        .. code-block:: python

            figure = solution.create_gantt_chart_figure(title='Schedule', continuous=True)
            figure.update_layout(font_size=16, plot_bgcolor='whitesmoke')
            figure.write_image('schedule.svg')  # needs the package kaleido

        The chart has one row per machine and is as high as the number of machines needs. All labels disappear if you set
        a height that leaves less than about 41 pixels for a row. The numbers in a bar are the job and, below it, the
        task. A bar that is too narrow for them has none until you zoom in. The details of an operation are shown when
        the mouse is over its bar. The gray bars without numbers are the setups.

        There are eight colors, which can also be told apart with a color vision deficiency. With more than eight jobs
        some jobs share a color. Which ones depends on the schedule, so that jobs next to each other differ. The legend
        only lists the jobs if each of them has its own color.

        The chart has one trace per job, which is named after the job (``Job 0``), and one for all setups, which is named
        ``setup``. create_gantt_chart_html_file and iplot_gantt_chart draw the same figure.

        See get_operation_list_for_machine for how operations are placed within the working hours.

        :type title: str
        :param title: name of the gantt chart

        :type start_date: datetime.date
        :param start_date: date to start the schedule from, defaults to today

        :type start_time: datetime.time
        :param start_time: start time of the work day

        :type end_time: datetime.time
        :param end_time: end time of the work day, on the next day if it is earlier than start_time

        :type continuous: bool
        :param continuous: if true work goes on around the clock from start_time of the first day, end_time is not used

        :type highlight_jobs: [int]
        :param highlight_jobs: ids of the jobs to highlight, all other jobs are gray and have no labels. None or an empty
            list draws every job in color.

        :rtype: plotly.graph_objects.Figure
        :returns: gantt chart, a new figure for every call

        :raise: ValueError if highlight_jobs has an id that is not in the data
        """
        return make_gantt_chart_figure(
            self,
            title=title,
            start_date=start_date,
            start_time=start_time,
            end_time=end_time,
            continuous=continuous,
            highlight_jobs=highlight_jobs,
        )

    def iplot_gantt_chart(
        self,
        title: str = 'Gantt Chart',
        start_date: datetime.date | None = None,
        start_time: datetime.time = datetime.time(hour=8, minute=0),
        end_time: datetime.time = datetime.time(hour=20, minute=0),
        continuous: bool = False,
        highlight_jobs: Iterable[AnyInt] | None = None,
    ) -> None:
        """
        Plots a gantt chart of this Solution in an ipython notebook.

        See get_operation_list_for_machine for how operations are placed within the working hours.

        :type title: str
        :param title: name of the gantt chart

        :type start_date: datetime.date
        :param start_date: date to start the schedule from, defaults to today

        :type start_time: datetime.time
        :param start_time: start time of the work day

        :type end_time: datetime.time
        :param end_time: end time of the work day, on the next day if it is earlier than start_time

        :type continuous: bool
        :param continuous: if true work goes on around the clock from start_time of the first day, end_time is not used

        :type highlight_jobs: [int]
        :param highlight_jobs: ids of the jobs to highlight, see create_gantt_chart_figure

        :returns: None

        :raise: ValueError if highlight_jobs has an id that is not in the data
        """
        create_gantt_chart(
            self,
            '',
            title=title,
            start_date=start_date,
            start_time=start_time,
            end_time=end_time,
            iplot_bool=True,
            continuous=continuous,
            highlight_jobs=highlight_jobs,
        )

    def create_gantt_chart_html_file(
        self,
        output_path: StrPath,
        title: str = 'Gantt Chart',
        start_date: datetime.date | None = None,
        start_time: datetime.time = datetime.time(hour=8, minute=0),
        end_time: datetime.time = datetime.time(hour=20, minute=0),
        auto_open: bool = False,
        continuous: bool = False,
        include_plotlyjs: IncludePlotlyjs = True,
        highlight_jobs: Iterable[AnyInt] | None = None,
    ) -> None:
        """
        Creates a gantt chart html file of the solution.

        See get_operation_list_for_machine for how operations are placed within the working hours.

        The chart is drawn by plotly.js, which is about 4.7 MB. include_plotlyjs decides where the html file gets it from:

        - True: it is in the html file, which works without an internet connection.
        - 'cdn': the html file loads it from the internet every time it is opened.
        - 'directory': the html file loads it from the file plotly.min.js in the same folder, which has to stay with it.
          The file is written if it is not there. One that is there is kept, so delete it after an update of plotly.

        For the address of another copy of plotly.js use the figure:
        create_gantt_chart_figure().write_html(output_path, include_plotlyjs='https://...').

        :type output_path: Path | str
        :param output_path: path to the gantt chart html file to create

        :type title: str
        :param title: name of the gantt chart

        :type start_date: datetime.date
        :param start_date: date to start the schedule from, defaults to today

        :type start_time: datetime.time
        :param start_time: start time of the work day

        :type end_time: datetime.time
        :param end_time: end time of the work day, on the next day if it is earlier than start_time

        :type auto_open: bool
        :param auto_open: if true the gantt chart html file is automatically opened in a browser

        :type continuous: bool
        :param continuous: if true work goes on around the clock from start_time of the first day, end_time is not used

        :type include_plotlyjs: bool | str
        :param include_plotlyjs: True, 'cdn' or 'directory', see above

        :type highlight_jobs: [int]
        :param highlight_jobs: ids of the jobs to highlight, see create_gantt_chart_figure

        :returns: None

        :raise: ValueError if include_plotlyjs has another value or highlight_jobs has an id that is not in the data
        """
        create_gantt_chart(
            self,
            output_path,
            title=title,
            start_date=start_date,
            start_time=start_time,
            end_time=end_time,
            iplot_bool=False,
            auto_open=auto_open,
            continuous=continuous,
            include_plotlyjs=include_plotlyjs,
            highlight_jobs=highlight_jobs,
        )

    def get_operation_list_for_machine(
        self,
        start_date: datetime.date | None = None,
        start_time: datetime.time = datetime.time(hour=8),
        end_time: datetime.time = datetime.time(hour=20),
        continuous: bool = False,
        machines: Container[AnyInt] | None = None,
    ) -> list[Operation]:
        """
        Gets a list of Operations for a machine or set of machines.

        The operations are scheduled in the order of this Solution. Each one starts as soon as its machine is free and
        all operations of its job with a lower sequence number are finished. If continuous is false it is also kept
        within the working hours, which are from start_time to end_time on every day of the week:

        - The setup and the run of an operation are one block that is not interrupted. If the block does not fit into
          what is left of the working day, the operation starts at the beginning of the next working day.
        - An operation that is longer than a whole working day starts at the beginning of a working day and runs past
          end_time until it is finished. The operations after it start within the working hours again.
        - If end_time is earlier than start_time the working day is a shift that ends on the next day,
          e.g. 22:00 to 06:00.
        - If end_time is equal to start_time work goes on around the clock, which is the same as continuous=True.

        The makespan of this Solution is that of the continuous schedule, a schedule within working hours can take
        longer.

        :type start_date: datetime.date
        :param start_date: date to start the schedule from, defaults to today

        :type start_time: datetime.time
        :param start_time: start time of the work day

        :type end_time: datetime.time
        :param end_time: end time of the work day, on the next day if it is earlier than start_time

        :type continuous: bool
        :param continuous: if true work goes on around the clock from start_time of the first day, end_time is not used

        :type machines: [int]
        :param machines: list of machine ids, or None

        :rtype: [Operation]
        :returns: list of Operations
        """
        if start_date is None:
            # resolved here, at call time: a default of datetime.date.today() in the signature
            # is evaluated once at import and goes stale in a long running process
            start_date = datetime.date.today()

        start_datetime = datetime.datetime(
            year=start_date.year,
            month=start_date.month,
            day=start_date.day,
            hour=start_time.hour,
            minute=start_time.minute,
            second=start_time.second,
        )
        if not continuous:
            # the difference is negative if the working day ends after midnight, the modulo corrects that
            day_length = (
                datetime.timedelta(
                    hours=end_time.hour - start_time.hour,
                    minutes=end_time.minute - start_time.minute,
                    seconds=end_time.second - start_time.second,
                )
                % _ONE_DAY
            )

        if continuous or not day_length:
            operations = self._schedule_continuously(start_datetime)
        else:
            operations = self._schedule_within_working_hours(start_datetime, day_length)

        return [operation for operation in operations if machines is None or operation.machine in machines]

    def _iterate_with_durations(self) -> Iterator[tuple[AnyInt, AnyInt, AnyInt, AnyInt, AnyInt, float]]:
        """
        Iterates over the operations of this Solution in scheduling order.

        :rtype: iterator
        :returns: tuples (job_id, task_id, sequence, machine, setup, runtime), where setup and runtime are in minutes
        """
        # latest (job, task) that was processed on each machine
        previous_on_machine: list[tuple[AnyInt, AnyInt]] = [(-1, -1)] * self.data.total_number_of_machines

        for job_id, task_id, sequence, machine in self.operation_2d_array:
            setup = self.data.get_setup_time(job_id, task_id, *previous_on_machine[machine])
            runtime = self.data.get_runtime(job_id, task_id, machine)
            previous_on_machine[machine] = (job_id, task_id)
            yield job_id, task_id, sequence, machine, setup, runtime

    def _schedule_continuously(self, start_datetime: datetime.datetime) -> list[Operation]:
        """
        Schedules the operations of this Solution without regard to working hours.

        :type start_datetime: datetime.datetime
        :param start_datetime: start of the schedule

        :rtype: [Operation]
        :returns: list of Operations in scheduling order
        """
        result = []
        num_jobs = self.data.total_number_of_jobs
        num_machines = self.data.total_number_of_machines

        # Waiting times are computed in minutes, exactly as the makespan is, and not from the datetimes,
        # which are rounded to microseconds.
        machine_makespans: list[float] = [0] * num_machines
        job_end: list[float] = [0] * num_jobs  # latest end of an operation of the job
        job_ready: list[float] = [0] * num_jobs  # end of all operations of the job with a lower sequence number
        job_sequence: list[AnyInt] = [0] * num_jobs
        machine_datetimes = [start_datetime] * num_machines

        for job_id, task_id, sequence, machine, setup, runtime in self._iterate_with_durations():
            if job_sequence[job_id] < sequence:
                job_ready[job_id] = job_end[job_id]
                job_sequence[job_id] = sequence

            wait = max(job_ready[job_id] - machine_makespans[machine], 0)
            operation_start = machine_datetimes[machine] + datetime.timedelta(minutes=wait)
            result.append(
                Operation(job_id, task_id, machine, float(wait), float(setup), float(runtime), operation_start)
            )

            machine_datetimes[machine] = operation_start + datetime.timedelta(minutes=setup + runtime)
            machine_makespans[machine] += runtime + wait + setup
            job_end[job_id] = max(machine_makespans[machine], job_end[job_id])

        return result

    def _schedule_within_working_hours(
        self, start_datetime: datetime.datetime, day_length: datetime.timedelta
    ) -> list[Operation]:
        """
        Schedules the operations of this Solution within the working hours.

        :type start_datetime: datetime.datetime
        :param start_datetime: start of the schedule and of the first working day

        :type day_length: datetime.timedelta
        :param day_length: length of a working day

        :rtype: [Operation]
        :returns: list of Operations in scheduling order
        """
        result = []
        num_jobs = self.data.total_number_of_jobs

        # Everything is in calendar time: an operation that was moved to the next day also delays
        # the operations of its job on other machines.
        machine_free = [start_datetime] * self.data.total_number_of_machines
        job_end = [start_datetime] * num_jobs  # latest end of an operation of the job
        job_ready = [start_datetime] * num_jobs  # end of all operations of the job with a lower sequence number
        job_sequence: list[AnyInt] = [0] * num_jobs

        for job_id, task_id, sequence, machine, setup, runtime in self._iterate_with_durations():
            if job_sequence[job_id] < sequence:
                job_ready[job_id] = job_end[job_id]
                job_sequence[job_id] = sequence

            operation_start = _get_start_within_working_hours(
                max(machine_free[machine], job_ready[job_id]),
                # added up the way Operation does it, a single timedelta can be rounded to a different microsecond
                datetime.timedelta(minutes=float(setup)) + datetime.timedelta(minutes=float(runtime)),
                start_datetime,
                day_length,
            )
            wait = (operation_start - machine_free[machine]) / datetime.timedelta(minutes=1)
            operation = Operation(job_id, task_id, machine, wait, float(setup), float(runtime), operation_start)
            result.append(operation)

            machine_free[machine] = operation.runtime_end_time
            job_end[job_id] = max(operation.runtime_end_time, job_end[job_id])

        return result
