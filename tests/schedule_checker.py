"""
Checks solutions and the files made from them against the instance, without using JSSP.

The checker reads the instance files itself and rebuilds the schedule from the operation list with
benchmarks/run_benchmark.py, which verifies the published benchmark results the same way. Of a Solution it only uses the
operation list and the makespans. Do not import JSSP here, and do not take a value from solution.data: a mistake in the
package would then be on both sides of the comparison.

    instance = read_fjs_instance(path)
    check_solution(instance, solution)
    solution.create_schedule_xlsx_file('schedule.xlsx')
    check_excel_file(instance, solution, 'schedule.xlsx')

Every check raises a ValueError that says what is wrong. test_schedule_checker.py makes sure that they do.
"""

import csv
import datetime
import importlib.util
import math
import re
import zipfile
from typing import NamedTuple
from xml.etree import ElementTree

from tests.util import project_root

# benchmarks/ is a folder of scripts, not a package, so the module is loaded from its path
_spec = importlib.util.spec_from_file_location('run_benchmark', project_root / 'benchmarks' / 'run_benchmark.py')
_run_benchmark = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_run_benchmark)

ONE_DAY = datetime.timedelta(days=1)
# The files have whole seconds, cut off and not rounded. The millisecond is for continuous schedules, which add up
# waiting times that are rounded to microseconds.
TOLERANCE = datetime.timedelta(seconds=1, milliseconds=1)


class Instance(NamedTuple):
    """An instance the way rebuild_schedule in run_benchmark.py takes it."""

    jobs: list  # jobs[job][task] = {machine: minutes}
    sequences: list | None = None  # sequences[job][task]
    setup_times: dict | None = None  # setup_times[job, task][previous job, previous task] = minutes


def read_fjs_instance(path):
    return Instance(_run_benchmark.parse_fjs(path))


def read_csv_instance(setup_times_file, machine_speeds_file, job_tasks_file):
    """
    Reads the three csv files that SpreadsheetData takes, in the same order. It refuses files that are not sorted.
    """
    with open(machine_speeds_file, newline='') as file:
        speeds = {int(row['Machine']): float(row['RunSpeed']) for row in csv.DictReader(file)}

    jobs, sequences, job_tasks = [], [], []
    with open(job_tasks_file, newline='') as file:
        for row in csv.DictReader(file):
            job, task = int(row['Job']), int(row['Task'])
            machines = [int(machine) for machine in row['Usable_Machines'].strip('[] ').split()]
            if (row.get('Processing_Times') or '').strip():
                run_times = [float(minutes) for minutes in row['Processing_Times'].strip('[] ').split()]
            else:
                run_times = [float(row['Pieces']) / speeds[machine] for machine in machines]

            if task == 0:
                jobs.append([])
                sequences.append([])
            jobs[job].append(dict(zip(machines, run_times, strict=True)))
            sequences[job].append(int(row['Sequence']))
            job_tasks.append((job, task))

    # the row is the task that is scheduled, the column is the task before it on the machine
    with open(setup_times_file, newline='') as file:
        rows = list(csv.reader(file))[1:]
    setup_times = {
        job_task: dict(zip(job_tasks, map(float, row[1:]), strict=True))
        for job_task, row in zip(job_tasks, rows, strict=True)
    }
    return Instance(jobs, sequences, setup_times)


def _get_operation_list(solution):
    return [[int(value) for value in row] for row in solution.operation_2d_array]


def rebuild_schedule(instance, solution):
    """
    Rebuilds the schedule from the operation list of a solution.

    :returns: list of (start of the setup, end of the setup, end) in minutes, in the order of the operations
    """
    return _run_benchmark.rebuild_schedule(
        instance.jobs, _get_operation_list(solution), instance.sequences, instance.setup_times
    )


def _is_close(minutes, expected):
    # run times are floating point numbers and their sums depend on the order, 1e-9 of a makespan is far below a second
    return math.isclose(minutes, expected, rel_tol=1e-9, abs_tol=1e-9)


def check_solution(instance, solution):
    """
    Checks that a solution is complete and feasible, and that its makespans are right.

    :returns: the makespan of the rebuilt schedule
    """
    machine_makespans = [0] * len(solution.machine_makespans)
    schedule = rebuild_schedule(instance, solution)
    for (_, _, _, machine), (_, _, end) in zip(_get_operation_list(solution), schedule, strict=True):
        machine_makespans[machine] = end
    makespan = max(machine_makespans)

    if not _is_close(solution.makespan, makespan):
        raise ValueError(f'the makespan is {solution.makespan}, but the schedule takes {makespan}')
    for machine, expected in enumerate(machine_makespans):
        if not _is_close(solution.machine_makespans[machine], expected):
            raise ValueError(
                f'the makespan of machine {machine} is {solution.machine_makespans[machine]}, '
                f'but its last operation ends at {expected}'
            )
    return makespan


def check_tabu_search(instance, solver):
    """
    Checks all solutions that tabu search returned, and that solver.solution is the best of them.
    """
    solutions = []
    for agent in solver.ts_agent_list:
        check_solution(instance, agent.initial_solution)
        solutions += [agent.best_solution, *agent.all_solutions]
    if solver.solution not in solutions:
        raise ValueError('the best solution is not one of the solutions of the agents')
    _check_best(instance, solver.solution, solutions)


def check_genetic_algorithm(instance, solver):
    """
    Checks all solutions that the genetic algorithm returned, and that none is better than solver.solution.
    """
    _check_best(instance, solver.solution, solver.ga_agent.initial_population + solver.ga_agent.result_population)


def _check_best(instance, best_solution, solutions):
    best = check_solution(instance, best_solution)
    lowest = min(check_solution(instance, solution) for solution in solutions)
    if best > lowest and not _is_close(best, lowest):
        raise ValueError(f'the best solution has the makespan {best}, but there is one with {lowest}')


class CalendarOperation(NamedTuple):
    """An operation as it is in a file or a chart."""

    job: int
    task: int
    machine: int
    start: datetime.datetime  # of the setup
    run_start: datetime.datetime  # also the end of the setup
    end: datetime.datetime


def check_excel_file(instance, solution, path, **working_hours):
    """
    Checks an excel file that Solution.create_schedule_xlsx_file wrote.

    :param working_hours: the other parameters that create_schedule_xlsx_file was called with
    """
    operations, makespans = read_excel_schedule(path)
    check_calendar(instance, solution, operations, **working_hours)

    for machine, makespan in makespans.items():
        shown = [(op.job, op.task) for op in operations if op.machine == machine]
        expected = [(row[0], row[1]) for row in _get_operation_list(solution) if row[3] == machine]
        if shown != expected:
            raise ValueError(f'the rows of machine {machine} are not in the order of the solution')

        on_machine = [op for op in operations if op.machine == machine]
        length = on_machine[-1].end - on_machine[0].start if on_machine else datetime.timedelta(0)
        if abs(makespan - length) > TOLERANCE:
            raise ValueError(f'machine {machine}: the makespan is {makespan}, but the rows below it take {length}')


def check_gantt_chart(instance, solution, figure, **working_hours):
    """
    Checks a figure that Solution.create_gantt_chart_figure returned.

    :param working_hours: the parameters for the working hours that create_gantt_chart_figure was called with
    """
    check_calendar(instance, solution, read_gantt_chart(figure), **working_hours)


def check_calendar(
    instance,
    solution,
    operations,
    start_date=None,
    start_time=datetime.time(8),
    end_time=datetime.time(20),
    continuous=False,
):
    """
    Checks calendar times against the solution they were made from. The rules are those in the docstring of
    Solution.get_operation_list_for_machine. The defaults are the same, except that None takes the date of the first
    operation, so that a test does not depend on whether midnight has passed.

    :param operations: CalendarOperations in any order
    """
    shown = {(op.job, op.task): op for op in operations}
    if len(shown) != len(operations):
        raise ValueError('an operation is there twice')
    rows = _get_operation_list(solution)
    difference = shown.keys() ^ {(job, task) for job, task, _, _ in rows}
    if difference:
        raise ValueError(f'these (job, task) are only in the output or only in the solution: {sorted(difference)}')

    if start_date is None:
        start_date = min(op.start for op in operations).date()
    first_start = datetime.datetime.combine(start_date, start_time)
    # length of a working day, which can end after midnight, or None if work goes on around the clock
    day_length = (datetime.datetime.combine(start_date, end_time) - first_start) % ONE_DAY
    if continuous or not day_length:
        day_length = None

    last_on_machine = {}
    done_in_job = {}
    for (job, task, sequence, machine), minutes in zip(rows, rebuild_schedule(instance, solution), strict=True):
        op = shown[job, task]
        name = f'job {job} task {task}'
        if op.machine != machine:
            raise ValueError(f'{name} is on machine {op.machine}, but the solution has it on machine {machine}')

        setup, run = (datetime.timedelta(minutes=end - start) for start, end in zip(minutes, minutes[1:], strict=False))
        if abs(op.run_start - op.start - setup) > TOLERANCE:
            raise ValueError(f'{name}: the setup takes {op.run_start - op.start} instead of {setup}')
        if abs(op.end - op.run_start - run) > TOLERANCE:
            raise ValueError(f'{name}: the run takes {op.end - op.run_start} instead of {run}')

        machine_free = last_on_machine.get(machine, first_start)
        if op.start < machine_free - TOLERANCE:
            raise ValueError(f'{name} starts at {op.start}, but machine {machine} is not free before {machine_free}')
        job_ready = max((end for other, end in done_in_job.get(job, []) if other < sequence), default=first_start)
        if op.start < job_ready - TOLERANCE:
            raise ValueError(f'{name} starts at {op.start}, but its job is not ready before {job_ready}')

        earliest_start = max(machine_free, job_ready)
        if day_length is None:
            is_late = op.start > earliest_start + TOLERANCE
            # the makespan is that of the continuous schedule, so all of its times are known in minutes
            if not is_late and abs(op.end - first_start - datetime.timedelta(minutes=minutes[-1])) > TOLERANCE:
                raise ValueError(f'{name} ends at {op.end}, which is not {minutes[-1]} minutes after {first_start}')
        else:
            is_late = _check_working_day(name, op, earliest_start, setup + run, first_start, day_length)
        if is_late:
            raise ValueError(f'{name} starts at {op.start}, but it could have started at {earliest_start}')

        last_on_machine[machine] = op.end
        done_in_job.setdefault(job, []).append((sequence, op.end))


def _check_working_day(name, op, earliest_start, duration, first_start, day_length):
    """
    Checks that an operation is within one working day, or starts with the day if it is longer than that.

    :returns: whether the operation starts later than it has to
    """

    def get_day_start(time):
        return first_start + (time - first_start) // ONE_DAY * ONE_DAY

    day_start = get_day_start(op.start)
    if op.end > day_start + day_length and not (duration > day_length and op.start == day_start):
        raise ValueError(
            f'{name} runs from {op.start} to {op.end}, outside the working hours from {day_start} to '
            f'{day_start + day_length}'
        )

    if op.start <= earliest_start + TOLERANCE:
        return False
    # it may only wait for the next working day, and only if it does not fit into the one before
    earliest_day_start = get_day_start(earliest_start)
    did_not_fit = earliest_start + duration + TOLERANCE > earliest_day_start + day_length
    return not (did_not_fit and op.start == earliest_day_start + ONE_DAY)


def read_first_sheet(xlsx_file):
    """Gets the text cells of the first worksheet, e.g. {'A1': 'Machine 0'}. pandas would need openpyxl for this."""
    namespace = {'x': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    with zipfile.ZipFile(xlsx_file) as archive:
        strings = ElementTree.fromstring(archive.read('xl/sharedStrings.xml')).findall('x:si', namespace)
        cells = ElementTree.fromstring(archive.read('xl/worksheets/sheet1.xml')).iterfind('.//x:c[@t="s"]', namespace)
        return {
            cell.get('r'): ''.join(strings[int(cell.find('x:v', namespace).text)].itertext()).strip() for cell in cells
        }


def read_excel_schedule(path):
    """
    Reads an excel file that Solution.create_schedule_xlsx_file wrote.

    :returns: the operations in the order of the rows, and the makespan of every machine as {machine: timedelta}
    """
    # {column: {row: text}}, both as numbers from 1
    columns = {}
    for cell, text in read_first_sheet(path).items():
        letters, row = re.fullmatch(r'([A-Z]+)(\d+)', cell).groups()
        column = 0
        for letter in letters:
            column = 26 * column + ord(letter) - ord('A') + 1
        columns.setdefault(column, {})[int(row)] = text

    operations, makespans = [], {}
    for column, names in sorted(columns.items()):
        machine_match = re.fullmatch(r'Machine (\d+)', names.get(1, ''))
        if machine_match is None:
            continue
        machine = int(machine_match[1])
        starts, ends = columns[column + 1], columns[column + 2]
        makespans[machine] = _parse_timedelta(starts[2])

        # the first operation is in the rows 4 (its setup) and 5 (its run)
        for row in range(4, max(names) + 1, 2):
            job, task = (int(number) for number in re.fullmatch(r'(\d+)_(\d+) setup', names[row]).groups())
            if names.get(row + 1) != f'{job}_{task} run':
                raise ValueError(f'machine {machine}: {names.get(row + 1)} comes after {names[row]}')
            start, setup_end, run_start, end = (
                datetime.datetime.fromisoformat(text)
                for text in (starts[row], ends[row], starts[row + 1], ends[row + 1])
            )
            if setup_end != run_start:
                raise ValueError(
                    f'job {job} task {task}: the run starts at {run_start}, but the setup ends at {setup_end}'
                )
            operations.append(CalendarOperation(job, task, machine, start, run_start, end))
    return operations, makespans


def _parse_timedelta(text):
    """Reads what str(timedelta) returns, e.g. '9 days, 1:03:20.500000', or '0' for a machine without operations."""
    if text == '0':
        return datetime.timedelta(0)
    days, hours, minutes, seconds = re.fullmatch(r'(?:(\d+) days?, )?(\d+):(\d+):([\d.]+)', text).groups()
    return datetime.timedelta(days=int(days or 0), hours=int(hours), minutes=int(minutes), seconds=float(seconds))


def read_gantt_chart(figure):
    """
    Reads a figure that Solution.create_gantt_chart_figure returned.

    :returns: the operations, by job
    """
    setups, runs = {}, {}
    for trace in figure.data:
        bars = setups if trace.name == 'setup' else runs
        for y, start, length, custom in zip(trace.y, trace.base, trace.x, trace.customdata, strict=True):
            job, task = int(custom[0]), int(custom[1])
            if bars is runs and trace.name != f'Job {job}':
                raise ValueError(f'job {job} task {task} is in the trace {trace.name}')
            if (job, task) in bars:
                raise ValueError(f'job {job} task {task} is there twice')
            # plotly has the length of a bar in milliseconds
            bars[job, task] = (y, start, start + datetime.timedelta(milliseconds=int(length)))

    if setups.keys() != runs.keys():
        raise ValueError('not every operation has one bar for its setup and one for its run')
    operations = []
    for (job, task), (y, run_start, end) in runs.items():
        setup_y, start, setup_end = setups[job, task]
        if (setup_y, setup_end) != (y, run_start):
            raise ValueError(f'job {job} task {task}: the run does not follow the setup')
        machine = int(re.fullmatch(r'Machine-(\d+)', y)[1])
        operations.append(CalendarOperation(job, task, machine, start, run_start, end))
    return operations
