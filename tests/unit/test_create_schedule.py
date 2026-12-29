import datetime
from pathlib import Path

import pytest

from JSSP.solution import Solution
from JSSP.solution._schedule_creator import _get_n_colors, make_gantt_chart_figure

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
    fig = make_gantt_chart_figure(csv_data_solution_factory.get_solution(), title='test title', continuous=True)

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


@pytest.mark.parametrize('n', [1, 2, 10, 50])
def test_job_colors(n):
    colors = _get_n_colors(n)
    assert len(set(colors)) == n, 'the colors should be distinct'
    assert _get_n_colors(n) == colors, 'the colors should not change between calls'
    for rgb in colors:
        assert len(rgb) == 3
        assert all(0 <= channel <= 255 for channel in rgb)
