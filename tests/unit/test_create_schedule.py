import datetime
from pathlib import Path

import pytest

from JSSP import FJSData, SolutionFactory
from JSSP.solution import Solution
from tests.schedule_checker import check_excel_file, check_gantt_chart, check_solution, read_fjs_instance
from tests.util import fjs_data

output_formats = pytest.mark.parametrize(
    'create_file, suffix',
    [
        pytest.param(Solution.create_schedule_xlsx_file, '.xlsx', id='xlsx'),
        pytest.param(Solution.create_gantt_chart_html_file, '.html', id='html'),
    ],
)


@pytest.fixture
def output_file(tmp_path):
    # the folder does not exist yet, so the package has to create it
    return tmp_path / 'schedules' / 'test_output'


@output_formats
@pytest.mark.parametrize(
    'path_type, with_suffix',
    [
        pytest.param(Path, False, id='path-without-suffix'),
        pytest.param(Path, True, id='path-with-suffix'),
        pytest.param(str, True, id='string'),
    ],
)
def test_create_continuous_schedule(
    csv_data_solution_factory, output_file, create_file, suffix, path_type, with_suffix
):
    expected_file = output_file.with_suffix(suffix)

    solution = csv_data_solution_factory.get_solution()
    create_file(solution, path_type(expected_file if with_suffix else output_file), continuous=True)

    assert expected_file.exists()
    expected_file.unlink()  # fails on Windows if the package left the file open


@output_formats
def test_create_schedule_with_start_and_end_times(csv_data_solution_factory, output_file, create_file, suffix):
    create_file(
        csv_data_solution_factory.get_solution(),
        output_file,
        start_date=datetime.date.today(),
        start_time=datetime.time(10, 0),
        end_time=datetime.time(21, 0),
    )

    expected_file = output_file.with_suffix(suffix)
    assert expected_file.exists()
    expected_file.unlink()  # fails on Windows if the package left the file open


def test_gantt_chart_figure_contents(csv_data, csv_data_solution_factory):
    solution = csv_data_solution_factory.get_solution()
    fig = solution.create_gantt_chart_figure(title='test title', continuous=True)

    assert fig.layout.title.text == 'test title'

    # one row per machine, machine 0 at the top (plotly lists the y categories bottom to top)
    assert list(fig.layout.yaxis.categoryarray) == [
        f'Machine-{machine}' for machine in reversed(range(csv_data.total_number_of_machines))
    ]

    # one series for the setup times and one per job
    assert {trace.name for trace in fig.data} == {'setup'} | {
        f'Job {job}' for job in range(csv_data.total_number_of_jobs)
    }

    # every operation is drawn as two bars: its setup and its run
    assert sum(len(trace.y) for trace in fig.data) == 2 * csv_data.total_number_of_tasks


@pytest.fixture(
    params=[
        'setup_times_example',  # setup times, and tasks that share a sequence number
        'Brandimarte_Mk08',
        'Dauzere_18a',  # the largest instance, with 387 tasks
        'Hurink_vdata_orb7',  # has a processing time of 0
    ]
)
def instance_and_solution(request, csv_instance, csv_data_solution_factory):
    """
    An instance as the independent checker reads it, and a random solution of it from JSSP.
    """
    if request.param == 'setup_times_example':
        return csv_instance, csv_data_solution_factory.get_solution()
    path = fjs_data / request.param.split('_')[0] / f'{request.param}.fjs'
    return read_fjs_instance(path), SolutionFactory(FJSData(path)).get_solution()


@pytest.mark.parametrize(
    'hours',
    [
        pytest.param({}, id='default-hours'),
        pytest.param({'continuous': True}, id='continuous'),
        pytest.param({'start_time': datetime.time(22), 'end_time': datetime.time(6)}, id='night-shift'),
        pytest.param({'start_time': datetime.time(9, 30, 15), 'end_time': datetime.time(17, 45)}, id='uneven-hours'),
        # most operations of setup_times_example are longer than this day
        pytest.param({'start_time': datetime.time(9), 'end_time': datetime.time(10)}, id='short-day'),
    ],
)
def test_schedule_matches_the_solution(instance_and_solution, tmp_path, hours):
    instance, solution = instance_and_solution
    # the schedule runs into the next year
    hours = {'start_date': datetime.date(2026, 12, 30), **hours}

    check_solution(instance, solution)
    solution.create_schedule_xlsx_file(tmp_path / 'schedule.xlsx', **hours)
    check_excel_file(instance, solution, tmp_path / 'schedule.xlsx', **hours)
    check_gantt_chart(instance, solution, solution.create_gantt_chart_figure(**hours), **hours)
