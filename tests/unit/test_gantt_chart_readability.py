"""
Tests what makes the gantt chart readable: the labels on the bars, the hover text, the colors, the legend and
highlight_jobs. The times of the bars are tested in test_working_hours.py.

plotly.js decides in the browser which labels fit into their bar. That is not tested here, only that it is told to.
"""

import datetime
import itertools
import re

import numpy as np
import plotly.io as pio
import pytest

from JSSP import FJSData
from JSSP.solution import Solution, _schedule_creator
from JSSP.solution._schedule_creator import _JOB_COLORS, _SETUP_COLOR, _format_duration

START_DATE = datetime.date(2026, 12, 30)
COLORS = [color for color, _ in _JOB_COLORS]

# simulation of color vision deficiencies in linear RGB: Machado, Oliveira and Fernandes (2009), severity 1.0
COLOR_VISION = {
    'normal': np.eye(3),
    'protanopia': [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
    'deuteranopia': [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.011820, 0.042940, 0.968881]],
    'tritanopia': [[1.255528, -0.076749, -0.178779], [-0.078411, 0.930809, 0.147602], [0.004733, 0.691367, 0.303900]],
}


def get_linear_rgb(color):
    rgb = np.array([int(color[i : i + 2], 16) for i in (1, 3, 5)]) / 255
    return np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)


def get_contrast(color, other_color):
    """Contrast ratio of WCAG 2, from 1 to 21."""
    dark, light = sorted(get_linear_rgb(c) @ [0.2126, 0.7152, 0.0722] for c in (color, other_color))
    return (light + 0.05) / (dark + 0.05)


def get_oklab(color, vision):
    """Coordinates in the OKLab color space, in which distances are about as large as people see them."""
    rgb = np.clip(COLOR_VISION[vision] @ get_linear_rgb(color), 0, 1)
    lms = [[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566]]
    lms.append([0.0883024619, 0.2817188376, 0.6299787005])
    lab = [[0.2104542553, 0.7936177850, -0.0040720468], [1.9779984951, -2.4285922050, 0.4505937099]]
    lab.append([0.0259040371, 0.7827717662, -0.8086757660])
    return lab @ np.cbrt(lms @ rgb)


def make_solution(tmp_path, tasks, num_machines):
    """
    Makes a Solution without setup times.

    :param tasks: (job, machine, processing time) of every task in scheduling order. The tasks of a job are one after
        the other and each of them can run on one machine only.
    """
    jobs = {}
    for job, machine, processing_time in tasks:
        jobs.setdefault(job, []).append((machine, processing_time))
    lines = [f'{len(jobs)} {num_machines} 1']
    for _, job_tasks in sorted(jobs.items()):
        lines.append(' '.join([str(len(job_tasks)), *(f'1 {machine + 1} {time}' for machine, time in job_tasks)]))
    file = tmp_path / 'instance.fjs'
    file.write_text('\n'.join(lines) + '\n')

    next_task = dict.fromkeys(jobs, 0)
    operations = []
    for job, machine, _ in tasks:
        operations.append([job, next_task[job], next_task[job], machine])
        next_task[job] += 1
    return Solution(FJSData(file), np.array(operations, dtype=np.intc))


@pytest.fixture
def solution(csv_data_solution_factory):
    return csv_data_solution_factory.get_solution()


@pytest.fixture
def few_jobs(tmp_path):
    return make_solution(tmp_path, [(0, 0, 30), (1, 0, 45), (0, 1, 90), (2, 1, 600)], num_machines=2)


@pytest.fixture
def many_jobs(tmp_path):
    # Two rounds of 20 jobs on one machine, so a job has up to four neighbors. In the second one the neighbors are eight
    # numbers apart: with eight colors, giving them out in the order of the job numbers is not enough.
    second_round = sorted(range(20), key=lambda job: job % 8)
    return make_solution(tmp_path, [(job, 0, 60) for job in [*range(20), *second_round]], num_machines=1)


def get_traces(figure):
    traces = {trace.name: trace for trace in figure.data}
    assert len(traces) == len(figure.data)
    return traces


def fill(template, trace, bar):
    """Fills in a template as plotly.js does, for the values that the templates of the gantt chart use."""
    text = re.sub(r'%{customdata\[(\d+)]}', lambda match: str(trace.customdata[bar][int(match[1])]), template)
    text = text.replace('<extra></extra>', '')
    assert '%' not in text
    return re.sub('</?b>', '', text).split('<br>')


def get_drawn_figures(solution, tmp_path, monkeypatch, **options):
    """Gets the figure from each public method that draws a gantt chart."""
    figures = [solution.create_gantt_chart_figure(start_date=START_DATE, **options)]
    monkeypatch.setattr(_schedule_creator, 'plot', lambda figure, **kwargs: figures.append(figure))
    monkeypatch.setattr(_schedule_creator, 'iplot', figures.append)
    solution.create_gantt_chart_html_file(tmp_path / 'chart.html', start_date=START_DATE, **options)
    solution.iplot_gantt_chart(start_date=START_DATE, **options)
    assert len(figures) == 3
    return figures


# bars


@pytest.mark.parametrize('continuous', [True, False])
def test_one_bar_per_setup_and_run_with_exact_times(solution, continuous):
    figure = solution.create_gantt_chart_figure(start_date=START_DATE, continuous=continuous)

    bars = []
    for trace in figure.data:
        for machine, start, milliseconds in zip(trace.y, trace.base, trace.x, strict=True):
            bars.append((trace.name, machine, start, start + datetime.timedelta(milliseconds=float(milliseconds))))

    expected = []
    for operation in solution.get_operation_list_for_machine(START_DATE, continuous=continuous):
        times = [operation.setup_start_time, operation.setup_end_time, operation.runtime_end_time]
        setup_start, setup_end, run_end = (time.replace(microsecond=0) for time in times)
        expected.append(('setup', f'Machine-{operation.machine}', setup_start, setup_end))
        expected.append((f'Job {operation.job_id}', f'Machine-{operation.machine}', setup_end, run_end))

    assert sorted(bars) == sorted(expected)
    # the chart begins and ends with the schedule
    assert figure.layout.xaxis.range == (min(bar[2] for bar in bars), max(bar[3] for bar in bars))


def test_every_machine_has_a_row(tmp_path):
    # machine 0 and the last two machines are not used
    figure = make_solution(tmp_path, [(0, 1, 10)], num_machines=4).create_gantt_chart_figure()
    assert figure.layout.yaxis.categoryarray == ('Machine-3', 'Machine-2', 'Machine-1', 'Machine-0')
    assert figure.layout.yaxis.range == (-0.5, 3.5)


def test_height_follows_the_number_of_machines(tmp_path):
    heights = [
        make_solution(tmp_path, [(0, 0, 10)], num_machines).create_gantt_chart_figure().layout.height
        for num_machines in (1, 2, 15)
    ]
    row_height = heights[1] - heights[0]
    assert heights[2] - heights[0] == 14 * row_height
    # a label has two lines, which need about 1.3 times the font size each, and plotly.js wants 3 pixels around it
    assert 0.8 * row_height > 2 * 1.3 * _schedule_creator._LABEL_FONT['size'] + 6


def test_line_around_a_bar_does_not_hide_a_short_run(tmp_path):
    figure = make_solution(tmp_path, [(0, 0, 1), (0, 0, 1000), (0, 0, 1)], 1).create_gantt_chart_figure()
    assert get_traces(figure)['Job 0'].marker.line.width == (0, 1, 0)


# labels and hover text


def test_label_and_hover_text(few_jobs):
    figure = few_jobs.create_gantt_chart_figure(start_date=START_DATE, continuous=True)
    traces = get_traces(figure)
    assert figure.layout.xaxis.title.text == 'Labels: job number, task number below it'

    # the second task of job 0 starts when the first one is finished
    job = traces['Job 0']
    assert fill(job.texttemplate, job, 1) == ['0', '1']
    assert fill(job.hovertemplate, job, 1) == [
        'Job 0, task 1',
        'Machine 1, sequence 1',
        'Start: 2026-12-30 08:30:00',
        'End: 2026-12-30 10:00:00',
        'Setup: 0 min',
        'Run: 1 h 30 min',
    ]


def test_hover_text_of_every_operation(solution):
    traces = get_traces(solution.create_gantt_chart_figure(start_date=START_DATE))
    operations = solution.get_operation_list_for_machine(START_DATE)
    assert any(operation.setup > 0 for operation in operations)

    bar_of_job = dict.fromkeys(traces, 0)
    for i, (operation, row) in enumerate(zip(operations, solution.operation_2d_array.tolist(), strict=True)):
        times = [operation.setup_start_time, operation.setup_end_time, operation.runtime_end_time]
        start, setup_end, end = (time.replace(microsecond=0) for time in times)
        name = f'Job {operation.job_id}'
        expected = [
            f'{name}, task {operation.task_id}',
            f'Machine {operation.machine}, sequence {row[2]}',
            f'Start: {start}',
            f'End: {end}',
            f'Setup: {_format_duration(setup_end - start)}',
            f'Run: {_format_duration(end - setup_end)}',
        ]
        job, bar = traces[name], bar_of_job[name]
        bar_of_job[name] += 1
        assert fill(job.hovertemplate, job, bar) == expected
        assert fill(job.texttemplate, job, bar) == [str(operation.job_id), str(operation.task_id)]
        assert fill(traces['setup'].hovertemplate, traces['setup'], i) == [f'Setup of {expected[0]}', *expected[1:]]


@pytest.mark.parametrize(
    'seconds, expected',
    [
        (0, '0 min'),
        (45, '45 s'),
        (9 * 60, '9 min'),
        (2 * 3600 + 5, '2 h 5 s'),
        (3600 + 30 * 60 + 1, '1 h 30 min 1 s'),
        (50 * 3600, '50 h'),
    ],
)
def test_format_duration(seconds, expected):
    assert _format_duration(datetime.timedelta(seconds=seconds)) == expected


def test_only_labels_that_fit_are_shown(solution):
    figure = solution.create_gantt_chart_figure()
    traces = get_traces(figure)
    assert not traces.pop('setup').texttemplate
    for trace in traces.values():
        # inside the bar, not turned, and in its full size
        assert (trace.textposition, trace.textangle) == ('inside', 0)
        assert trace.insidetextfont.size == figure.layout.uniformtext.minsize
    assert figure.layout.uniformtext.mode == 'hide'
    # dragging the mouse zooms in on a period of time, which makes bars wider and so shows more labels
    assert figure.layout.yaxis.fixedrange and not figure.layout.xaxis.fixedrange


# colors


@pytest.mark.parametrize('color, label_color', _JOB_COLORS)
def test_labels_have_enough_contrast(color, label_color):
    # what WCAG 2 level AA asks for text of this size
    assert get_contrast(color, label_color) >= 4.5


@pytest.mark.parametrize(
    'vision, min_distance', [('normal', 15), ('protanopia', 8), ('deuteranopia', 8), ('tritanopia', 6)]
)
def test_any_two_colors_can_be_told_apart(vision, min_distance):
    # for comparison: the smallest distance between the hues that 50 jobs had in JSSP 2.2 is below 2
    colors = {color: get_oklab(color, vision) for color in [*COLORS, _SETUP_COLOR]}
    distances = {
        (color, other_color): 100 * np.linalg.norm(colors[color] - colors[other_color])
        for color, other_color in itertools.combinations(colors, 2)
    }
    assert len(distances) == 36
    assert min(distances.values()) >= min_distance, min(distances, key=distances.get)


def test_labels_have_the_color_that_goes_with_their_bar(solution):
    traces = get_traces(solution.create_gantt_chart_figure())
    del traces['setup']
    # all eight are used, light and dark labels
    assert {(trace.marker.color, trace.insidetextfont.color) for trace in traces.values()} == set(_JOB_COLORS)


def test_few_jobs_have_their_own_color(few_jobs):
    traces = get_traces(few_jobs.create_gantt_chart_figure())
    assert [traces[f'Job {job}'].marker.color for job in range(3)] == COLORS[:3]


def test_jobs_next_to_each_other_have_different_colors(many_jobs):
    figure = many_jobs.create_gantt_chart_figure(start_date=START_DATE, continuous=True)
    colors = {name: trace.marker.color for name, trace in get_traces(figure).items()}
    assert colors.pop('setup') == _SETUP_COLOR

    jobs = many_jobs.operation_2d_array[:, 0].tolist()
    neighbors = [(job, next_job) for job, next_job in itertools.pairwise(jobs) if job != next_job]
    assert len(neighbors) >= 38
    assert not [(a, b) for a, b in neighbors if colors[f'Job {a}'] == colors[f'Job {b}']]

    # 20 jobs share 8 colors
    times_used = [list(colors.values()).count(color) for color in COLORS]
    assert sum(times_used) == 20
    assert set(times_used) <= {2, 3}

    assert many_jobs.create_gantt_chart_figure(start_date=START_DATE, continuous=True) == figure


def test_default_template_of_plotly_is_used(few_jobs, monkeypatch):
    # the line between two bars has the color of the background
    def get_background_and_lines():
        figure = few_jobs.create_gantt_chart_figure()
        lines = {trace.marker.line.color for trace in figure.data if trace.name != 'setup'}
        return figure.layout.template.layout.plot_bgcolor, lines

    monkeypatch.setattr(pio.templates, 'default', 'plotly')
    assert get_background_and_lines() == ('white', {'white'})
    monkeypatch.setattr(pio.templates, 'default', 'plotly_dark')
    assert get_background_and_lines() == ('rgb(17,17,17)', {'rgb(17,17,17)'})
    monkeypatch.setattr(pio.templates, 'default', None)
    assert get_background_and_lines() == (None, {'white'})


# legend


def get_legend(figure):
    return [trace.name for trace in figure.data if trace.showlegend]


def test_legend_with_few_jobs(few_jobs):
    # there are no setups in this chart
    assert get_legend(few_jobs.create_gantt_chart_figure()) == ['Job 0', 'Job 1', 'Job 2']


def test_legend_with_many_jobs(solution, many_jobs):
    # the colors do not say which job it is, so the legend only explains the setups
    assert get_legend(solution.create_gantt_chart_figure()) == ['setup']
    assert get_legend(many_jobs.create_gantt_chart_figure()) == []


@pytest.mark.parametrize('num_highlighted, entries', [(None, 1), (3, 4), (4, 5), (7, 8), (8, 9)])
def test_legend_has_space_below_the_title(solution, num_highlighted, entries):
    # A chart that is 500 pixels wide shows four entries on a line. The title ends 40 pixels below the top.
    jobs = None if num_highlighted is None else range(num_highlighted)
    figure = solution.create_gantt_chart_figure(highlight_jobs=jobs)
    assert len(get_legend(figure)) == entries
    lines = -(-entries // 4)
    assert figure.layout.margin.t >= 40 + 19 * lines
    # the rows of the machines do not get smaller for it
    plain = solution.create_gantt_chart_figure()
    assert figure.layout.height - figure.layout.margin.t == plain.layout.height - plain.layout.margin.t


# highlight_jobs


def test_highlight_jobs_in_all_charts(solution, tmp_path, monkeypatch):
    jobs = [31, 3]
    figure, *other_figures = get_drawn_figures(solution, tmp_path, monkeypatch, highlight_jobs=jobs)
    assert other_figures == [figure, figure]

    traces = get_traces(figure)
    setups = traces.pop('setup')
    for name, trace in traces.items():
        if name in ('Job 31', 'Job 3'):
            assert trace.marker.color in COLORS
            assert trace.opacity is None
            assert trace.texttemplate
        else:
            assert trace.marker.color not in COLORS
            assert trace.opacity < 0.5
            assert not trace.texttemplate
        assert trace.hovertemplate
    assert [opacity == 1 for opacity in setups.marker.opacity] == [row[0] in jobs for row in setups.customdata]
    assert traces['Job 31'].marker.color != traces['Job 3'].marker.color
    assert get_legend(figure) == ['Job 3', 'Job 31', 'setup']


def test_highlighting_does_not_change_the_times(solution):
    plain = solution.create_gantt_chart_figure(start_date=START_DATE)
    highlighted = solution.create_gantt_chart_figure(start_date=START_DATE, highlight_jobs=[0])
    for trace, highlighted_trace in zip(plain.data, highlighted.data, strict=True):
        for attribute in ('name', 'y', 'base', 'x', 'customdata'):
            assert highlighted_trace[attribute] == trace[attribute]


def test_highlighted_job_keeps_its_color(many_jobs):
    plain = get_traces(many_jobs.create_gantt_chart_figure())
    for job in range(20):
        highlighted = get_traces(many_jobs.create_gantt_chart_figure(highlight_jobs=[job]))
        assert highlighted[f'Job {job}'].marker.color == plain[f'Job {job}'].marker.color


def test_highlighted_jobs_do_not_share_a_color(many_jobs):
    plain = get_traces(many_jobs.create_gantt_chart_figure())
    for jobs in (range(8), range(8, 16), range(12, 20)):
        highlighted = get_traces(many_jobs.create_gantt_chart_figure(highlight_jobs=jobs))
        colors = [highlighted[f'Job {job}'].marker.color for job in jobs]
        assert len(set(colors)) == len(jobs)
        # only the jobs that would share a color got another one
        plain_colors = [plain[f'Job {job}'].marker.color for job in jobs]
        assert sum(a == b for a, b in zip(colors, plain_colors, strict=True)) == len(set(plain_colors))


def test_more_highlighted_jobs_than_colors(many_jobs):
    figure = many_jobs.create_gantt_chart_figure(highlight_jobs=range(9))
    assert [trace.opacity is None for trace in figure.data] == [True] * 9 + [False] * 11 + [True]
    assert get_legend(figure) == []


def test_highlight_jobs_accepts_numpy_ids_and_repetitions(solution):
    expected = solution.create_gantt_chart_figure(start_date=START_DATE, highlight_jobs=[2, 5])
    for jobs in (np.array([2, 5]), (2, 5, 2), {2, 5}):
        assert solution.create_gantt_chart_figure(start_date=START_DATE, highlight_jobs=jobs) == expected


def test_highlighting_no_job_is_the_plain_chart(solution):
    figure = solution.create_gantt_chart_figure(start_date=START_DATE)
    assert solution.create_gantt_chart_figure(start_date=START_DATE, highlight_jobs=[]) == figure
    assert solution.create_gantt_chart_figure(start_date=START_DATE, highlight_jobs=None) == figure


@pytest.mark.parametrize('jobs, unknown', [([50], '50'), ([0, -1, 60], '-1, 60'), (['3'], "'3'")])
def test_unknown_job_is_refused(solution, tmp_path, jobs, unknown):
    message = re.escape(f'highlight_jobs has unknown job ids: [{unknown}]. The job ids are 0 to 49.')
    with pytest.raises(ValueError, match=message):
        solution.create_gantt_chart_figure(highlight_jobs=jobs)
    with pytest.raises(ValueError, match=message):
        solution.iplot_gantt_chart(highlight_jobs=jobs)
    with pytest.raises(ValueError, match=message):
        solution.create_gantt_chart_html_file(tmp_path / 'charts' / 'chart.html', highlight_jobs=jobs)
    assert not list(tmp_path.iterdir()), 'the folder should not be created'
