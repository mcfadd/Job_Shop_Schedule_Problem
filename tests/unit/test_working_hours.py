"""
Tests the calendar times of the schedules that are made from a Solution: the operation list, the excel file and the
gantt chart.
"""

import datetime
import random
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import numpy as np
import pandas as pd
import pytest

from JSSP.data import FJSData, SpreadsheetData
from JSSP.solution import Solution, SolutionFactory, _schedule_creator

DATA_DIR = Path(__file__).parents[2] / 'data'
START_DATE = datetime.date(2026, 12, 30)  # the schedules run into the next month and year
ONE_DAY = datetime.timedelta(days=1)

# Datetimes have microseconds. A continuous schedule adds up waiting times that are rounded to microseconds,
# so its times can be off by a few of them. A schedule within working hours is exact.
ROUNDING = datetime.timedelta(milliseconds=1)


@pytest.fixture(scope='module')
def instances():
    example = DATA_DIR / 'setup_times_example'
    return {
        'setup_times_example': SpreadsheetData(
            example / 'sequenceDependencyMatrix.csv', example / 'machineRunSpeed.csv', example / 'jobTasks.csv'
        ),
        'Barnes_mt10c1': FJSData(DATA_DIR / 'fjs_data/Barnes/Barnes_mt10c1.fjs'),
    }


def get_random_solution(data, seed):
    random.seed(seed)
    np.random.seed(seed)
    return SolutionFactory(data).get_solution()


def minutes(value):
    return datetime.timedelta(minutes=float(value))


def check_operation_list(solution, operations, tolerance=datetime.timedelta(0)):
    """
    Checks everything that has to hold with and without working hours.

    Returns the earliest possible start of every operation: when its machine is free and its job is ready.
    """
    data = solution.data
    rows = solution.operation_2d_array.tolist()

    # every operation is there once, on its machine, and in the order of the solution
    assert [(op.job_id, op.task_id, op.machine) for op in operations] == [(row[0], row[1], row[3]) for row in rows]

    earliest_starts = []
    for i, (operation, (job, task, sequence, machine)) in enumerate(zip(operations, rows, strict=True)):
        index = data.job_task_index_matrix[job, task]
        previous_on_machine = [j for j in range(i) if rows[j][3] == machine]
        predecessors_in_job = [j for j, row in enumerate(rows) if row[0] == job and row[2] < sequence]

        # the setup and the run last as long as the instance says, and the run follows the setup directly
        setup = 0
        if previous_on_machine:
            previous_job, previous_task = rows[previous_on_machine[-1]][:2]
            setup = data.sequence_dependency_matrix[index, data.job_task_index_matrix[previous_job, previous_task]]
        assert operation.setup == setup
        assert operation.runtime == data.task_processing_times_matrix[index, machine]
        assert operation.setup_end_time - operation.setup_start_time == minutes(setup)
        assert operation.runtime_end_time - operation.setup_end_time == minutes(operation.runtime)

        # no overlap on the machine, and no start before the operations that come first in the job have ended
        start = datetime.datetime.combine(START_DATE, datetime.time(0))
        machine_free = max((operations[j].runtime_end_time for j in previous_on_machine), default=start)
        job_ready = max((operations[j].runtime_end_time for j in predecessors_in_job), default=start)
        assert operation.setup_start_time >= machine_free - tolerance
        assert operation.setup_start_time >= job_ready - tolerance

        # wait is the time that the machine is idle before the operation
        if previous_on_machine:
            assert abs(machine_free + minutes(operation.wait) - operation.setup_start_time) <= ROUNDING

        earliest_starts.append(max(machine_free, job_ready))

    return earliest_starts


def check_working_hours(operations, earliest_starts, start_time, end_time):
    """Checks that every operation is in the working hours, and that none starts later than necessary."""

    def get_working_day(time):
        """Gets the start and end of the last working day that began at or before time."""
        day = time.date() if time.time() >= start_time else time.date() - ONE_DAY
        ends_on = day if end_time > start_time else day + ONE_DAY
        return datetime.datetime.combine(day, start_time), datetime.datetime.combine(ends_on, end_time)

    first_day_start = datetime.datetime.combine(START_DATE, start_time)
    number_of_long_operations = 0
    for operation, earliest_start in zip(operations, earliest_starts, strict=True):
        start = operation.setup_start_time
        day_start, day_end = get_working_day(start)
        duration = operation.runtime_end_time - start

        assert first_day_start <= start <= day_end
        if duration <= day_end - day_start:
            assert operation.runtime_end_time <= day_end
        else:
            assert start == day_start
            number_of_long_operations += 1

        earliest_start = max(earliest_start, first_day_start)
        if start != earliest_start:
            # it was moved to the next working day, because it did not fit into the one before
            assert start == day_start
            assert earliest_start > day_start - ONE_DAY
            assert earliest_start + duration > day_end - ONE_DAY

    return number_of_long_operations


@pytest.mark.parametrize('seed', range(5))
@pytest.mark.parametrize('instance', ['setup_times_example', 'Barnes_mt10c1'])
@pytest.mark.parametrize(
    'start_time, end_time',
    [
        pytest.param(datetime.time(8), datetime.time(20), id='day'),
        pytest.param(datetime.time(9, 30, 15), datetime.time(17, 45), id='uneven'),
        pytest.param(datetime.time(22), datetime.time(6), id='over-midnight'),
        pytest.param(datetime.time(14), datetime.time(0), id='until-midnight'),
    ],
)
def test_operations_are_within_working_hours(instances, instance, start_time, end_time, seed):
    solution = get_random_solution(instances[instance], seed)

    operations = solution.get_operation_list_for_machine(START_DATE, start_time, end_time)

    earliest_starts = check_operation_list(solution, operations)
    assert check_working_hours(operations, earliest_starts, start_time, end_time) == 0


@pytest.mark.parametrize('seed', range(5))
@pytest.mark.parametrize(
    'start_time, end_time',
    [
        pytest.param(datetime.time(9), datetime.time(13), id='day'),
        pytest.param(datetime.time(22), datetime.time(2), id='over-midnight'),
    ],
)
def test_operations_longer_than_a_working_day(instances, start_time, end_time, seed):
    data = instances['setup_times_example']
    solution = get_random_solution(data, seed)

    operations = solution.get_operation_list_for_machine(START_DATE, start_time, end_time)

    earliest_starts = check_operation_list(solution, operations)
    number_of_long_operations = check_working_hours(operations, earliest_starts, start_time, end_time)
    assert 0 < number_of_long_operations < data.total_number_of_tasks


@pytest.mark.parametrize('seed', range(5))
@pytest.mark.parametrize('instance', ['setup_times_example', 'Barnes_mt10c1'])
def test_continuous_operation_list(instances, instance, seed):
    solution = get_random_solution(instances[instance], seed)

    operations = solution.get_operation_list_for_machine(START_DATE, datetime.time(8), continuous=True)

    earliest_starts = check_operation_list(solution, operations, tolerance=ROUNDING)
    start = datetime.datetime.combine(START_DATE, datetime.time(8))
    for operation, earliest_start in zip(operations, earliest_starts, strict=True):
        assert abs(operation.setup_start_time - max(earliest_start, start)) <= ROUNDING
    makespan = max(operation.runtime_end_time for operation in operations) - start
    assert abs(makespan - minutes(solution.makespan)) <= ROUNDING


def get_calendar_times(operations):
    return [(op.setup_start_time, op.setup_end_time, op.runtime_end_time) for op in operations]


def test_equal_start_and_end_time_means_around_the_clock(instances):
    solution = get_random_solution(instances['setup_times_example'], seed=0)

    around_the_clock = solution.get_operation_list_for_machine(START_DATE, datetime.time(8), datetime.time(8))
    continuous = solution.get_operation_list_for_machine(START_DATE, datetime.time(8), continuous=True)

    assert get_calendar_times(around_the_clock) == get_calendar_times(continuous)


@pytest.mark.parametrize('continuous', [False, True])
def test_operations_of_some_machines(instances, continuous):
    solution = get_random_solution(instances['setup_times_example'], seed=0)

    all_operations = solution.get_operation_list_for_machine(START_DATE, continuous=continuous)
    operations = solution.get_operation_list_for_machine(START_DATE, continuous=continuous, machines=[1, 3])

    # the operations on the other machines still count, they are only left out of the result
    assert {op.machine for op in operations} == {1, 3}
    assert get_calendar_times(operations) == get_calendar_times(op for op in all_operations if op.machine in (1, 3))


# A small case with a known schedule. The run times are in minutes, the working day has 720 of them.
RUNTIMES = [
    # machine 0, machine 1
    [300, 300],  # job 0
    [300, 60],  # job 1
    [900, 60],  # job 2, the first task is longer than a working day
    [60, 690],  # job 3, the second task fills a whole working day together with its setup
]
SETUP = 30
SCHEDULING_ORDER = [(0, 0), (1, 0), (0, 1), (1, 1), (2, 0), (2, 1), (3, 0), (3, 1)]

# (job, task): start of the setup, end of the setup, end of the run
EXPECTED_WITHIN_WORKING_HOURS = {
    (0, 0): ('2026-12-30 08:00:00', '2026-12-30 08:00:00', '2026-12-30 13:00:00'),
    (1, 0): ('2026-12-30 13:00:00', '2026-12-30 13:30:00', '2026-12-30 18:30:00'),
    (0, 1): ('2026-12-30 13:00:00', '2026-12-30 13:00:00', '2026-12-30 18:00:00'),
    (1, 1): ('2026-12-30 18:30:00', '2026-12-30 19:00:00', '2026-12-30 20:00:00'),
    (2, 0): ('2026-12-31 08:00:00', '2026-12-31 08:30:00', '2026-12-31 23:30:00'),
    (2, 1): ('2027-01-01 08:00:00', '2027-01-01 08:30:00', '2027-01-01 09:30:00'),
    (3, 0): ('2027-01-01 08:00:00', '2027-01-01 08:30:00', '2027-01-01 09:30:00'),
    (3, 1): ('2027-01-02 08:00:00', '2027-01-02 08:30:00', '2027-01-02 20:00:00'),
}
EXPECTED_CONTINUOUS = {
    (0, 0): ('2026-12-30 08:00:00', '2026-12-30 08:00:00', '2026-12-30 13:00:00'),
    (1, 0): ('2026-12-30 13:00:00', '2026-12-30 13:30:00', '2026-12-30 18:30:00'),
    (0, 1): ('2026-12-30 13:00:00', '2026-12-30 13:00:00', '2026-12-30 18:00:00'),
    (1, 1): ('2026-12-30 18:30:00', '2026-12-30 19:00:00', '2026-12-30 20:00:00'),
    (2, 0): ('2026-12-30 18:30:00', '2026-12-30 19:00:00', '2026-12-31 10:00:00'),
    (2, 1): ('2026-12-31 10:00:00', '2026-12-31 10:30:00', '2026-12-31 11:30:00'),
    (3, 0): ('2026-12-31 10:00:00', '2026-12-31 10:30:00', '2026-12-31 11:30:00'),
    (3, 1): ('2026-12-31 11:30:00', '2026-12-31 12:00:00', '2026-12-31 23:30:00'),
}
# The same schedule for a shift from 22:00 to 10:00, which is as long as the default working day but starts 14 hours later.
EXPECTED_IN_NIGHT_SHIFT = {
    operation: tuple(str(datetime.datetime.fromisoformat(time) + datetime.timedelta(hours=14)) for time in times)
    for operation, times in EXPECTED_WITHIN_WORKING_HOURS.items()
}
all_variants = pytest.mark.parametrize(
    'hours, expected',
    [
        pytest.param({}, EXPECTED_WITHIN_WORKING_HOURS, id='default-hours'),
        pytest.param(
            {'start_time': datetime.time(22), 'end_time': datetime.time(10)}, EXPECTED_IN_NIGHT_SHIFT, id='night-shift'
        ),
        pytest.param({'continuous': True}, EXPECTED_CONTINUOUS, id='continuous'),
    ],
)


@pytest.fixture
def small_solution(tmp_path):
    """The task of a job that comes first runs on machine 0, the second one on machine 1."""
    lines = ['4 2 1'] + [f'2 1 1 {first} 1 2 {second}' for first, second in RUNTIMES]
    fjs_file = tmp_path / 'small.fjs'
    fjs_file.write_text('\n'.join(lines))
    data = FJSData(fjs_file)
    data.sequence_dependency_matrix[:] = SETUP
    operations = [[job, task, task, task] for job, task in SCHEDULING_ORDER]
    return Solution(data, np.array(operations, dtype=np.intc))


@all_variants
def test_operation_list_of_small_case(small_solution, hours, expected):
    operations = small_solution.get_operation_list_for_machine(START_DATE, **hours)

    assert {
        (op.job_id, op.task_id): tuple(str(time) for time in times)
        for op, times in zip(operations, get_calendar_times(operations), strict=True)
    } == expected


def read_first_sheet(xlsx_file):
    """Gets the text cells of the first worksheet, e.g. {'A1': 'Machine 0'}. pandas would need openpyxl for this."""
    namespace = {'x': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    with zipfile.ZipFile(xlsx_file) as archive:
        strings = ElementTree.fromstring(archive.read('xl/sharedStrings.xml')).findall('x:si', namespace)
        cells = ElementTree.fromstring(archive.read('xl/worksheets/sheet1.xml')).iterfind('.//x:c[@t="s"]', namespace)
        return {
            cell.get('r'): ''.join(strings[int(cell.find('x:v', namespace).text)].itertext()).strip() for cell in cells
        }


@all_variants
def test_excel_file_of_small_case(small_solution, tmp_path, hours, expected):
    output_file = tmp_path / 'schedule.xlsx'
    small_solution.create_schedule_xlsx_file(output_file, start_date=START_DATE, **hours)

    expected_cells = {}
    for machine, columns in enumerate(['ABC', 'EFG']):
        # task 0 of every job runs on machine 0 and task 1 on machine 1
        operations = [operation for operation in SCHEDULING_ORDER if operation[1] == machine]
        first_start = datetime.datetime.fromisoformat(expected[operations[0]][0])
        last_end = datetime.datetime.fromisoformat(expected[operations[-1]][2])
        rows = [
            [f'Machine {machine}'],
            ['Makespan =', str(last_end - first_start)],
            ['Job_Task', 'Start', 'End'],
        ]
        for job, task in operations:
            setup_start, setup_end, run_end = expected[job, task]
            rows.append([f'{job}_{task} setup', setup_start, setup_end])
            rows.append([f'{job}_{task} run', setup_end, run_end])
        for row_number, row in enumerate(rows, start=1):
            expected_cells |= {f'{column}{row_number}': value for column, value in zip(columns, row, strict=False)}

    assert read_first_sheet(output_file) == expected_cells


@pytest.mark.parametrize('in_notebook', [False, True])
@all_variants
def test_gantt_chart_of_small_case(small_solution, tmp_path, monkeypatch, hours, expected, in_notebook):
    # the figure is taken from the call that would write or show it, so that the public methods are tested
    figures = []
    monkeypatch.setattr(
        _schedule_creator, 'iplot' if in_notebook else 'plot', lambda fig, **kwargs: figures.append(fig)
    )
    if in_notebook:
        small_solution.iplot_gantt_chart(start_date=START_DATE, **hours)
    else:
        small_solution.create_gantt_chart_html_file(tmp_path / 'chart.html', start_date=START_DATE, **hours)
    (fig,) = figures

    bars = []
    for trace in fig.data:
        for machine, start, length in zip(trace.y, trace.base, trace.x, strict=True):
            start = pd.Timestamp(start)
            bars.append((machine, trace.name, str(start), str(start + pd.to_timedelta(length, unit='ms'))))

    expected_bars = []
    for (job, task), (setup_start, setup_end, run_end) in expected.items():
        expected_bars.append((f'Machine-{task}', 'setup', setup_start, setup_end))
        expected_bars.append((f'Machine-{task}', f'Job {job}', setup_end, run_end))

    assert sorted(bars) == sorted(expected_bars)
