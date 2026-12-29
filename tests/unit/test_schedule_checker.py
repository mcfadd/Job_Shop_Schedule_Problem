"""
Tests the independent checker in tests/schedule_checker.py: it reads the same instance as JSSP, agrees with a schedule
that was worked out by hand, and finds mistakes in solutions and in the files that are made from them.
"""

import datetime
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from JSSP import SpreadsheetData
from JSSP.solution import Solution
from tests import schedule_checker
from tests.schedule_checker import (
    Instance,
    check_excel_file,
    check_gantt_chart,
    check_genetic_algorithm,
    check_solution,
    check_tabu_search,
    read_csv_instance,
    rebuild_schedule,
)
from tests.util import project_root

START_DATE = datetime.date(2026, 12, 30)
MINUTE = datetime.timedelta(minutes=1)

# A small instance that has everything: tasks with the same sequence number (0_1 and 0_2), run times that follow from
# the pieces and run times that are given, setup times that depend on the direction, and pairs that are not allowed.
SMALL_INSTANCE = {
    'sequenceDependencyMatrix.csv': """\
,0_0,0_1,0_2,1_0
0_0,-1,6,6,8
0_1,1,-1,1,9
0_2,-1,1,-1,2
1_0,3,5,-1,-1
""",
    'machineRunSpeed.csv': """\
Machine,RunSpeed
0,10
1,20
""",
    'jobTasks.csv': """\
Job,Task,Sequence,Usable_Machines,Pieces,Processing_Times
0,0,0,[0 1],100,
0,1,1,[1],200,
0,2,1,[0],,[7.5]
1,0,0,[0],999,[4]
""",
}
OPERATIONS = [[0, 0, 0, 0], [1, 0, 0, 0], [0, 1, 1, 1], [0, 2, 1, 0]]
# start of the setup, end of the setup, end
SCHEDULE = [
    (0, 0, 10),  # 0_0 on machine 0
    (10, 13, 17),  # 1_0 on machine 0, after a setup of 3
    (10, 10, 20),  # 0_1 on machine 1, waits for 0_0
    (17, 19, 26.5),  # 0_2 on machine 0, after a setup of 2. It may overlap with 0_1, which has the same sequence number
]
MACHINE_MAKESPANS = [26.5, 20]


@pytest.fixture
def small_files(tmp_path):
    for name, text in SMALL_INSTANCE.items():
        (tmp_path / name).write_text(text)
    return [tmp_path / name for name in SMALL_INSTANCE]


@pytest.fixture
def small_instance(small_files):
    return read_csv_instance(*small_files)


@pytest.fixture
def small_solution(small_files):
    return Solution(SpreadsheetData(*small_files), np.array(OPERATIONS, dtype=np.intc))


def test_checker_does_not_import_jssp():
    subprocess.run(
        [sys.executable, '-c', 'import sys, tests.schedule_checker; sys.exit("JSSP" in sys.modules)'],
        cwd=project_root,
        check=True,
        timeout=60,
    )


def assert_same_instance(instance, data):
    job_tasks = [(job, task) for job, tasks in enumerate(instance.jobs) for task in range(len(tasks))]
    assert len(job_tasks) == data.total_number_of_tasks
    for job, task in job_tasks:
        assert instance.sequences[job][task] == data.get_job(job).get_task(task).get_sequence()
        for machine in range(data.total_number_of_machines):
            # JSSP has -1 for a machine that cannot run the task
            assert instance.jobs[job][task].get(machine, -1) == data.get_runtime(job, task, machine)
        for previous in job_tasks:
            assert instance.setup_times[job, task][previous] == data.get_setup_time(job, task, *previous)


def test_reads_the_same_instance_as_jssp(csv_data, csv_instance):
    assert_same_instance(csv_instance, csv_data)


def test_reads_the_same_small_instance_as_jssp(small_files, small_instance):
    assert_same_instance(small_instance, SpreadsheetData(*small_files))


def test_schedule_worked_out_by_hand(small_instance, small_solution):
    assert rebuild_schedule(small_instance, small_solution) == SCHEDULE
    assert check_solution(small_instance, small_solution) == max(MACHINE_MAKESPANS)
    # JSSP agrees
    assert list(small_solution.machine_makespans) == MACHINE_MAKESPANS


@pytest.mark.parametrize(
    'operations, problem',
    [
        pytest.param(OPERATIONS[:-1], 'only 2 of 3 tasks are scheduled', id='missing'),
        pytest.param([*OPERATIONS, OPERATIONS[-1]], 'task 2 is scheduled twice', id='twice'),
        pytest.param([*OPERATIONS[:-1], [0, 3, 1, 0]], 'job 0 task 3 is not in the instance', id='unknown-task'),
        pytest.param([*OPERATIONS[:-1], [0, 2, 0, 0]], 'has sequence number 1, not 0', id='wrong-sequence'),
        pytest.param(
            [OPERATIONS[3], *OPERATIONS[1:3], OPERATIONS[0]], 'task 2 is scheduled out of order', id='swapped'
        ),
        pytest.param([*OPERATIONS[:-1], [0, 2, 1, 1]], 'task 2 cannot run on machine 1', id='wrong-machine'),
        pytest.param(
            [OPERATIONS[0], OPERATIONS[3], *OPERATIONS[1:3]],
            'job 0 task 2 must not run directly after job 0 task 0',
            id='forbidden-pair',
        ),
        # feasible, but another schedule than the one that the makespan was computed for
        pytest.param([[0, 0, 0, 1], *OPERATIONS[1:]], 'the schedule takes 16', id='other-machine'),
    ],
)
def test_wrong_operation_list(small_instance, small_solution, operations, problem):
    small_solution.operation_2d_array = np.array(operations, dtype=np.intc)

    with pytest.raises(ValueError, match=problem):
        check_solution(small_instance, small_solution)


@pytest.mark.parametrize(
    'setup_times_of_task_0_2, problem',
    [
        pytest.param({}, 'job 0 task 2 must not run directly after job 1 task 0', id='forbidden-pair'),
        pytest.param({(1, 0): 2}, 'the makespan is 26.5, but the schedule takes 31.5', id='other-makespan'),
    ],
)
def test_transposed_setup_times(small_instance, small_solution, setup_times_of_task_0_2, problem):
    setup_times = small_instance.setup_times
    transposed = {row: {column: setup_times[column][row] for column in setup_times} for row in setup_times}
    transposed[0, 2] |= setup_times_of_task_0_2

    with pytest.raises(ValueError, match=problem):
        check_solution(small_instance._replace(setup_times=transposed), small_solution)


def test_wrong_makespans(small_instance, small_solution):
    small_solution.makespan += 0.001
    with pytest.raises(ValueError, match='the makespan is 26.501, but the schedule takes 26.5'):
        check_solution(small_instance, small_solution)

    small_solution.makespan = 26.5
    small_solution.machine_makespans[1] = 19
    with pytest.raises(ValueError, match='the makespan of machine 1 is 19.0, but its last operation ends at 20'):
        check_solution(small_instance, small_solution)


def test_solution_that_is_not_the_best(small_instance, small_solution):
    better = Solution(small_solution.data, np.array([[0, 0, 0, 1], *OPERATIONS[1:]], dtype=np.intc))
    solver = SimpleNamespace(
        solution=small_solution,
        ga_agent=SimpleNamespace(initial_population=[small_solution], result_population=[better]),
        ts_agent_list=[
            SimpleNamespace(initial_solution=small_solution, best_solution=solution, all_solutions=[solution])
            for solution in (small_solution, better)
        ],
    )

    for check in check_genetic_algorithm, check_tabu_search:
        with pytest.raises(ValueError, match='the best solution has the makespan 26.5, but there is one with 16'):
            check(small_instance, solver)

    solver.solution = better
    check_genetic_algorithm(small_instance, solver)
    check_tabu_search(small_instance, solver)

    del solver.ts_agent_list[1]
    with pytest.raises(ValueError, match='is not one of the solutions of the agents'):
        check_tabu_search(small_instance, solver)


# Mistakes in the operations that the excel file and the gantt chart are made from. These are, in this order, 0_0, 1_0,
# 0_1 and 0_2 with the times of the schedule above, starting at 08:00.


def move(operation, time):
    operation.setup_start_time += time
    operation.setup_end_time += time
    operation.runtime_end_time += time


def leave_out(operations):
    operations.pop()


def repeat(operations):
    operations.append(operations[-1])


def change_machine(operations):
    operations[3].machine = 1


def forget_setup(operations):
    operations[3].setup_start_time = operations[3].setup_end_time


def run_a_minute_longer(operations):
    operations[3].runtime_end_time += MINUTE


def start_before_machine_is_free(operations):
    move(operations[3], -MINUTE)


def start_before_job_is_ready(operations):
    move(operations[2], -MINUTE)


def start_a_minute_late(operations):
    move(operations[3], MINUTE)


def start_a_day_late(operations):
    move(operations[3], datetime.timedelta(days=1))


def change_places(operations):
    # 1_0 and 0_2 follow each other on machine 0
    _, first, _, second = operations
    length = second.runtime_end_time - second.setup_start_time
    move(second, first.setup_start_time - second.setup_start_time)
    move(first, length)


mistakes = pytest.mark.parametrize(
    'make_mistake, problem',
    [
        (leave_out, r'only in the output or only in the solution: \[\(0, 2\)\]'),
        (repeat, 'there twice'),
        (change_machine, 'job 0 task 2 is on machine 1, but the solution has it on machine 0'),
        (forget_setup, 'job 0 task 2: the setup takes 0:00:00 instead of 0:02:00'),
        (run_a_minute_longer, 'job 0 task 2: the run takes 0:08:30 instead of 0:07:30'),
        (start_before_machine_is_free, 'job 0 task 2 starts at .* 08:16:00, but machine 0 is not free before'),
        (start_before_job_is_ready, 'job 0 task 1 starts at .* 08:09:00, but its job is not ready before'),
        (start_a_minute_late, 'job 0 task 2 starts at .* 08:18:00, but it could have started at .* 08:17:00'),
        (start_a_day_late, 'job 0 task 2 starts at 2026-12-31 08:17:00, but it could have started at 2026-12-30'),
        (change_places, 'job 1 task 0 starts at .* 08:19:30, but it could have started at .* 08:10:00'),
    ],
)
outputs = pytest.mark.parametrize('output', ['excel', 'gantt'])


@pytest.fixture
def check_output(small_instance, small_solution, tmp_path, monkeypatch):
    """
    Function that creates an excel file or a gantt chart of small_solution with a mistake in it, and checks it.
    """

    def check(output, make_mistake, made_with=None, **hours):
        operations = small_solution.get_operation_list_for_machine(START_DATE, **(made_with or hours))
        make_mistake(operations)
        monkeypatch.setattr(Solution, 'get_operation_list_for_machine', lambda *args, **kwargs: operations)
        if output == 'excel':
            path = tmp_path / 'schedule.xlsx'
            small_solution.create_schedule_xlsx_file(path)
            check_excel_file(small_instance, small_solution, path, start_date=START_DATE, **hours)
        else:
            figure = small_solution.create_gantt_chart_figure()
            check_gantt_chart(small_instance, small_solution, figure, start_date=START_DATE, **hours)

    return check


@pytest.mark.parametrize('continuous', [False, True])
@outputs
@mistakes
def test_mistake_in_the_output(check_output, output, make_mistake, problem, continuous):
    check_output(output, lambda operations: None, continuous=continuous)

    with pytest.raises(ValueError, match=problem):
        check_output(output, make_mistake, continuous=continuous)


@outputs
def test_output_that_ignores_the_working_hours(check_output, output):
    hours = {'start_time': datetime.time(8), 'end_time': datetime.time(8, 15)}
    with pytest.raises(
        ValueError, match='job 1 task 0 runs from .* 08:10:00 to .* 08:17:00, outside the working hours'
    ):
        check_output(output, lambda operations: None, made_with={'continuous': True}, **hours)


@outputs
def test_waiting_for_the_next_day_without_a_reason(check_output, output):
    """0_2 would fit into the first day, but starts at the beginning of the second one."""

    def start_the_next_day(operations):
        move(operations[3], datetime.timedelta(days=1, minutes=-17))

    with pytest.raises(ValueError, match='job 0 task 2 starts at 2026-12-31 08:00:00, but it could have started at'):
        check_output(output, start_the_next_day)


@outputs
def test_small_delays_that_add_up(check_output, output):
    """Every operation is only a second late, which could be the rounding, but the last one ends two seconds late."""

    def start_later_and_later(operations):
        move(operations[1], datetime.timedelta(seconds=1))
        move(operations[3], datetime.timedelta(seconds=2))

    with pytest.raises(ValueError, match='job 0 task 2 ends at .* 08:26:32, which is not 26.5 minutes after'):
        check_output(output, start_later_and_later, continuous=True)


def test_rows_of_the_excel_file_in_another_order(check_output):
    def swap_rows(operations):
        operations[1], operations[3] = operations[3], operations[1]

    with pytest.raises(ValueError, match='the rows of machine 0 are not in the order of the solution'):
        check_output('excel', swap_rows)


# Mistakes in the file or in the chart itself.


@pytest.mark.parametrize(
    'cell, text, problem',
    [
        ('B2', '0:27:30', 'machine 0: the makespan is 0:27:30, but the rows below it take 0:26:30'),
        ('A9', '0_1 run', 'machine 0: 0_1 run comes after 0_2 setup'),
        (
            'B9',
            '2026-12-30 08:18:00',
            'the run starts at 2026-12-30 08:18:00, but the setup ends at 2026-12-30 08:19:00',
        ),
    ],
)
def test_wrong_cell_in_the_excel_file(small_instance, small_solution, tmp_path, monkeypatch, cell, text, problem):
    path = tmp_path / 'schedule.xlsx'
    small_solution.create_schedule_xlsx_file(path, start_date=START_DATE)
    cells = schedule_checker.read_first_sheet(path)
    monkeypatch.setattr(schedule_checker, 'read_first_sheet', lambda path: cells)
    check_excel_file(small_instance, small_solution, path, start_date=START_DATE)

    cells[cell] = text
    with pytest.raises(ValueError, match=problem):
        check_excel_file(small_instance, small_solution, path, start_date=START_DATE)


def test_wrong_bars_in_the_gantt_chart(small_instance, small_solution):
    def assert_wrong(figure, problem):
        with pytest.raises(ValueError, match=problem):
            check_gantt_chart(small_instance, small_solution, figure)

    figure = small_solution.create_gantt_chart_figure()
    figure.data[0].name = 'Job 1'
    assert_wrong(figure, 'job 0 task 0 is in the trace Job 1')

    figure = small_solution.create_gantt_chart_figure()
    setups = figure.data[-1]
    setups.base = [start + MINUTE for start in setups.base]
    assert_wrong(figure, 'job 0 task 0: the run does not follow the setup')

    for values in 'y', 'base', 'x', 'customdata':
        setups[values] = setups[values][1:]
    assert_wrong(figure, 'not every operation has one bar for its setup and one for its run')


def test_instance_without_setup_times(small_instance, small_solution):
    """The setup times and the sequence numbers are optional, and leaving them out makes a difference here."""
    with pytest.raises(ValueError, match='the schedule takes 21.5'):
        check_solution(small_instance._replace(setup_times=None), small_solution)
    with pytest.raises(ValueError, match='has sequence number 2, not 1'):
        check_solution(Instance(small_instance.jobs), small_solution)
