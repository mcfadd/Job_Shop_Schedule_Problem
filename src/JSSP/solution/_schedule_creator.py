from __future__ import annotations

import datetime
import math
from collections import Counter
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, TypedDict

import plotly.graph_objects as go
import plotly.io as pio
import xlsxwriter
from plotly.offline import iplot, plot

from .._types import AnyInt, IncludePlotlyjs, StrPath
from ..util import check_include_plotlyjs

if TYPE_CHECKING:
    # solution.py imports this module
    from .solution import Operation, Solution

# Colors for the bars of the jobs, each with the color of the labels on it. Any two of them can be told apart, also with
# protanopia, deuteranopia or tritanopia, and they work on a light and on a dark background.
# tests/unit/test_gantt_chart_readability.py measures this.
_JOB_COLORS = (
    ('#1b6ad4', '#ffffff'),  # blue
    ('#ccba14', '#191919'),  # yellow
    ('#b5360e', '#ffffff'),  # rust
    ('#45cae8', '#191919'),  # cyan
    ('#b180fc', '#191919'),  # violet
    ('#17a750', '#191919'),  # green
    ('#fe93a1', '#191919'),  # pink
    ('#9e3699', '#ffffff'),  # purple
)
_SETUP_COLOR = '#6b7f87'
# Jobs that are not highlighted are gray. Transparency makes them step back on a light and on a dark background.
_DIMMED_COLOR = '#808080'
_DIMMED_OPACITY = 0.3

# The labels have the job above the task because that is narrower than any text on one line. Arial has narrow digits.
_LABEL_FONT = {'family': 'Arial, Helvetica, sans-serif', 'size': 11}
_LABEL_KEY = 'Labels: job number, task number below it'
# height in pixels of the row of a machine, enough for a label
_ROW_HEIGHT = 46

# plotly fills in the customdata of a bar, see _get_bars
_LABEL_TEMPLATE = '<b>%{customdata[0]}</b><br>%{customdata[1]}'
_HOVER_TEMPLATE = (
    '<b>Job %{customdata[0]}, task %{customdata[1]}</b><br>'
    'Machine %{customdata[2]}, sequence %{customdata[3]}<br>'
    'Start: %{customdata[4]}<br>End: %{customdata[5]}<br>'
    'Setup: %{customdata[6]}<br>Run: %{customdata[7]}<extra></extra>'
)


class _Row(TypedDict):
    """
    An operation as the gantt chart shows it.
    """

    job: int
    task: int
    sequence: int
    machine: int
    setup_start: datetime.datetime
    setup_end: datetime.datetime
    run_end: datetime.datetime


def _get_bars(
    rows: list[_Row], start: Literal['setup_start', 'setup_end'], end: Literal['setup_end', 'run_end']
) -> dict[str, Any]:
    """
    Gets the arguments of a bar trace that has one bar per row, from row[start] to row[end].

    :type rows: [dict]
    :param rows: operations as make_gantt_chart_figure lists them

    :type start: str
    :param start: key of the time at which the bars start

    :type end: str
    :param end: key of the time at which the bars end

    :rtype: dict
    :returns: position and length of the bars, and what the templates of the label and the hover text need
    """
    return {
        'orientation': 'h',
        'y': [f'Machine-{row["machine"]}' for row in rows],
        'base': [row[start] for row in rows],
        # plotly wants the lengths on a date axis in milliseconds
        'x': [(row[end] - row[start]) // datetime.timedelta(milliseconds=1) for row in rows],
        'customdata': [
            [
                row['job'],
                row['task'],
                row['machine'],
                row['sequence'],
                str(row['setup_start']),
                str(row['run_end']),
                _format_duration(row['setup_end'] - row['setup_start']),
                _format_duration(row['run_end'] - row['setup_end']),
            ]
            for row in rows
        ],
    }


def _format_duration(duration: datetime.timedelta) -> str:
    """
    Formats a timedelta of whole seconds, e.g. '2 h 9 min', '45 min 30 s' or '0 min'.
    """
    minutes, seconds = divmod(int(duration.total_seconds()), 60)
    hours, minutes = divmod(minutes, 60)
    parts = [f'{value} {unit}' for value, unit in ((hours, 'h'), (minutes, 'min'), (seconds, 's')) if value]
    return ' '.join(parts) or '0 min'


def _check_highlight_jobs(highlight_jobs: Iterable[AnyInt] | None, num_jobs: int) -> list[int]:
    """
    Checks the highlight_jobs parameter of the gantt chart functions.

    :type highlight_jobs: [int]
    :param highlight_jobs: ids of the jobs to highlight, or None

    :type num_jobs: int
    :param num_jobs: number of jobs in the data

    :rtype: [int]
    :returns: the ids without repetitions, empty for None

    :raise: ValueError if there is no job with one of the ids
    """
    job_ids = [] if highlight_jobs is None else list(highlight_jobs)
    unknown = [job_id for job_id in job_ids if job_id not in range(num_jobs)]
    if unknown:
        raise ValueError(f'highlight_jobs has unknown job ids: {unknown}. The job ids are 0 to {num_jobs - 1}.')
    return list(dict.fromkeys(int(job_id) for job_id in job_ids))


def _assign_job_colors(operations: list[Operation], num_jobs: int, highlighted: Sequence[int] = ()) -> list[int]:
    """
    Assigns one of the _JOB_COLORS to every job.

    Every job gets its own color if there are enough of them, and then it is the same in every schedule. Otherwise jobs
    share colors, and which ones depends on the schedule: jobs that follow each other on a machine get different colors
    as far as possible, and all colors are used about equally often. The same schedule always gets the same colors.

    :type operations: [Operation]
    :param operations: operations in scheduling order

    :type num_jobs: int
    :param num_jobs: number of jobs in the data

    :type highlighted: [int]
    :param highlighted: ids of the highlighted jobs, which do not share a color as long as there are enough of them

    :rtype: [int]
    :returns: index of the color for every job
    """
    num_colors = len(_JOB_COLORS)
    if num_jobs <= num_colors:
        return list(range(num_jobs))

    # how often two jobs follow each other on a machine
    neighbors: list[Counter[AnyInt]] = [Counter() for _ in range(num_jobs)]
    previous_on_machine: dict[AnyInt, AnyInt] = {}
    for operation in operations:
        previous = previous_on_machine.get(operation.machine, operation.job_id)
        if previous != operation.job_id:
            neighbors[operation.job_id][previous] += 1
            neighbors[previous][operation.job_id] += 1
        previous_on_machine[operation.machine] = operation.job_id

    # Greedy graph coloring. The first pass gives every job a color, starting with the jobs that have the most neighbors.
    # In the passes after it a job only changes its color if that leaves fewer neighbors with the same one.
    order = sorted(range(num_jobs), key=lambda job_id: (-neighbors[job_id].total(), job_id))
    colors = [-1] * num_jobs  # none yet
    changed = True
    while changed:
        changed = False
        for job_id in order:
            times_next_to: Counter[int] = Counter()
            for other_job_id, count in neighbors[job_id].items():
                times_next_to[colors[other_job_id]] += count
            best = min(
                range(num_colors),
                key=lambda color: (times_next_to[color], color != colors[job_id], colors.count(color)),
            )
            if best != colors[job_id]:
                colors[job_id] = best
                changed = True

    # a highlighted job keeps its color unless another highlighted job already has it
    if len(highlighted) <= num_colors:
        taken: set[int] = set()
        for job_id in highlighted:
            if colors[job_id] in taken:
                kept = {colors[other_job_id] for other_job_id in highlighted}
                colors[job_id] = next(color for color in range(num_colors) if color not in kept | taken)
            taken.add(colors[job_id])
    return colors


def _check_output_path(output_path: StrPath, file_ext: str) -> Path:
    """
    Creates the output path if it doesnt exist.

    :type output_path: Path | str
    :param output_path: the output path to create

    :type file_ext: str
    :param file_ext: file extension of the output path

    :rtype: Path
    :return: the output path with the file extension
    """
    output_path = Path(output_path)
    if not output_path.parent.exists():
        output_path.parent.mkdir(parents=True)

    if output_path.suffix != file_ext:
        return output_path.with_suffix(file_ext)
    else:
        return output_path


def create_schedule_xlsx_file(
    solution: Solution,
    output_path: StrPath,
    start_date: datetime.date | None = None,
    start_time: datetime.time = datetime.time(hour=8, minute=0),
    end_time: datetime.time = datetime.time(hour=20, minute=0),
    continuous: bool = False,
) -> None:
    """
    Creates an excel file in the output_dir directory that contains the schedule for each machine of the solution parameter.

    :type solution: Solution
    :param solution: solution to create a schedule for

    :type output_path: Path | str
    :param output_path: path to the excel file to create

    :type start_date: datetime.date
    :param start_date: start date of the schedule, defaults to today

    :type start_time: datetime.time
    :param start_time: start time of the work day

    :type end_time: datetime.time
    :param end_time: end time of the work day, on the next day if it is earlier than start_time

    :type continuous: bool
    :param continuous: if true work goes on around the clock from start_time of the first day, end_time is not used

    :returns: None
    """
    output_path = _check_output_path(output_path, '.xlsx')

    # create an excel workbook and worksheet in output directory
    workbook = xlsxwriter.Workbook(f'{output_path}')
    colored = workbook.add_format({'bg_color': '#E7E6E6'})
    worksheet = workbook.add_worksheet('Schedule')

    col = 0
    machine: AnyInt
    # Write headers to excel worksheet and format cells
    for machine in range(solution.data.total_number_of_machines):
        worksheet.set_column(col, col, 12)
        worksheet.write(0, col, f'Machine {machine}')
        worksheet.write_row(2, col, ['Job_Task', 'Start', 'End'])
        worksheet.set_column(col + 1, col + 1, 20)
        worksheet.set_column(col + 2, col + 2, 20)
        worksheet.set_column(col + 3, col + 3, 2, colored)
        col += 4

    worksheet.set_row(2, 16, cell_format=colored)
    machine_current_row = [3] * solution.data.total_number_of_machines
    strftime = '%Y-%m-%d %H:%M:%S'
    operations = solution.get_operation_list_for_machine(start_date, start_time, end_time, continuous=continuous)
    for operation in operations:
        job_id = operation.job_id
        task_id = operation.task_id
        machine = operation.machine
        setup_start = operation.setup_start_time.strftime(strftime)
        setup_end = operation.setup_end_time.strftime(strftime)
        runtime_end = operation.runtime_end_time.strftime(strftime)

        worksheet.write_row(
            machine_current_row[machine], machine * 4, [f'{job_id}_{task_id} setup', setup_start, setup_end]
        )

        worksheet.write_row(
            machine_current_row[machine] + 1, machine * 4, [f'{job_id}_{task_id} run', setup_end, runtime_end]
        )

        machine_current_row[machine] += 2

    col = 0
    for machine in range(solution.data.total_number_of_machines):
        machine_operations = [op for op in operations if op.machine == machine]
        if len(machine_operations) > 0:
            s = machine_operations[0].setup_start_time
            e = machine_operations[-1].runtime_end_time
            makespan = str(e - s)
        else:
            makespan = '0'
        worksheet.write_row(1, col, ['Makespan =', makespan])
        col += 4

    workbook.close()


def create_gantt_chart(
    solution: Solution,
    output_path: StrPath,
    title: str = 'Gantt Chart',
    start_date: datetime.date | None = None,
    start_time: datetime.time = datetime.time(hour=8, minute=0),
    end_time: datetime.time = datetime.time(hour=20, minute=0),
    iplot_bool: bool = False,
    auto_open: bool = False,
    continuous: bool = False,
    include_plotlyjs: IncludePlotlyjs = True,
    highlight_jobs: Iterable[AnyInt] | None = None,
) -> None:
    """
    Creates a gantt chart html file of the solution parameters in the output_dir directory if iplot_bool is false,
    else it plots a gantt chart of the solution parameter in an ipyton notebook.

    :type solution: Solution
    :param solution: solution to create a schedule for

    :type output_path: Path | str
    :param output_path: path to the gantt chart file to create

    :type title: str
    :param title: name of the gantt chart

    :type start_date: datetime.date
    :param start_date: date to start the schedule from, defaults to today

    :type start_time: datetime.time
    :param start_time: start time of the work day

    :type end_time: datetime.time
    :param end_time: end time of the work day, on the next day if it is earlier than start_time

    :type iplot_bool: bool
    :param iplot_bool: if true plots the gantt chart in an ipyton notebook

    :type auto_open: bool
    :param auto_open: if true the gantt chart html file is automatically opened in a browser

    :type continuous: bool
    :param continuous: if true work goes on around the clock from start_time of the first day, end_time is not used

    :type include_plotlyjs: bool | str
    :param include_plotlyjs: True, 'cdn' or 'directory', see Solution.create_gantt_chart_html_file

    :type highlight_jobs: [int]
    :param highlight_jobs: ids of the jobs to highlight, see Solution.create_gantt_chart_figure

    :returns: None

    :raise: ValueError if include_plotlyjs has another value or highlight_jobs has an id that is not in the data
    """

    if not iplot_bool:
        check_include_plotlyjs(include_plotlyjs)

    fig = make_gantt_chart_figure(
        solution,
        title=title,
        start_date=start_date,
        start_time=start_time,
        end_time=end_time,
        continuous=continuous,
        highlight_jobs=highlight_jobs,
    )
    if iplot_bool:
        iplot(fig)
    else:
        output_path = _check_output_path(output_path, '.html')
        plot(fig, filename=str(output_path), auto_open=auto_open, include_plotlyjs=include_plotlyjs)


def make_gantt_chart_figure(
    solution: Solution,
    title: str = 'Gantt Chart',
    start_date: datetime.date | None = None,
    start_time: datetime.time = datetime.time(hour=8, minute=0),
    end_time: datetime.time = datetime.time(hour=20, minute=0),
    continuous: bool = False,
    highlight_jobs: Iterable[AnyInt] | None = None,
) -> go.Figure:
    """
    Makes the gantt chart of the solution parameter as a plotly figure, without showing or saving it.

    :type solution: Solution
    :param solution: solution to create a gantt chart for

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
    :param highlight_jobs: ids of the jobs to highlight, see Solution.create_gantt_chart_figure

    :rtype: plotly.graph_objects.Figure
    :returns: gantt chart with one row per machine, one trace per job and one trace for all setups

    :raise: ValueError if highlight_jobs has an id that is not in the data
    """
    num_jobs = solution.data.total_number_of_jobs
    num_machines = solution.data.total_number_of_machines
    highlighted = _check_highlight_jobs(highlight_jobs, num_jobs)

    operations = solution.get_operation_list_for_machine(start_date, start_time, end_time, continuous=continuous)
    rows: list[_Row] = [
        {
            'job': int(operation.job_id),
            'task': int(operation.task_id),
            'sequence': int(solution.data.get_job(operation.job_id).get_task(operation.task_id).sequence),
            'machine': int(operation.machine),
            # whole seconds, the same resolution the schedule excel file is written in
            'setup_start': operation.setup_start_time.replace(microsecond=0),
            'setup_end': operation.setup_end_time.replace(microsecond=0),
            'run_end': operation.runtime_end_time.replace(microsecond=0),
        }
        for operation in operations
    ]
    schedule_start = min(row['setup_start'] for row in rows)
    schedule_end = max(row['run_end'] for row in rows)
    # A line around a bar that is only a few pixels wide would hide it.
    min_length_for_line = (schedule_end - schedule_start) / 300

    # the background of plotly's own default template is blue, too close to some of the bars
    template = 'plotly_white' if pio.templates.default == 'plotly' else pio.templates.default
    fig = go.Figure(layout={'template': template})
    background = fig.layout.template.layout.plot_bgcolor or 'white'

    colors = _assign_job_colors(operations, num_jobs, highlighted)
    # the legend is of use only if every job in it has its own color
    jobs_in_legend = highlighted or range(num_jobs)
    if len(jobs_in_legend) > len(_JOB_COLORS):
        jobs_in_legend = []
    has_setups = any(row['setup_start'] < row['setup_end'] for row in rows)

    for job_id in range(num_jobs):
        job_rows = [row for row in rows if row['job'] == job_id]
        color, label_color = _JOB_COLORS[colors[job_id]]
        line_widths = [1 if row['run_end'] - row['setup_end'] >= min_length_for_line else 0 for row in job_rows]
        style: dict[str, Any]
        if highlighted and job_id not in highlighted:
            style = {'marker_color': _DIMMED_COLOR, 'opacity': _DIMMED_OPACITY}
        else:
            style = {
                'marker_color': color,
                'texttemplate': _LABEL_TEMPLATE,
                'textposition': 'inside',
                'insidetextanchor': 'middle',
                'insidetextfont': {'color': label_color, **_LABEL_FONT},
                'textangle': 0,
            }
        fig.add_bar(
            **_get_bars(job_rows, 'setup_end', 'run_end'),
            **style,
            # separates bars that follow each other without a setup
            marker_line={'color': background, 'width': line_widths},
            name=f'Job {job_id}',
            showlegend=job_id in jobs_in_legend,
            hovertemplate=_HOVER_TEMPLATE,
        )

    # the last trace, so that the lines around the runs do not hide the short setups
    fig.add_bar(
        **_get_bars(rows, 'setup_start', 'setup_end'),
        marker={
            'color': _SETUP_COLOR,
            'opacity': [1 if not highlighted or row['job'] in highlighted else _DIMMED_OPACITY for row in rows],
            'line': {'width': 0},
        },
        name='setup',
        showlegend=has_setups,
        hovertemplate='<b>Setup</b> of ' + _HOVER_TEMPLATE,
    )

    # space for the title and the legend, of which a narrow notebook only shows four entries on a line
    legend_lines = max(1, math.ceil((len(jobs_in_legend) + has_setups) / 4))
    top, bottom = 40 + 20 * legend_lines, 70
    fig.update_layout(
        title={'text': title, 'xref': 'paper', 'x': 0, 'y': 1, 'yanchor': 'top', 'pad': {'t': 20}},
        barmode='overlay',
        bargap=0.2,
        height=top + _ROW_HEIGHT * num_machines + bottom,
        margin={'l': 20, 'r': 20, 't': top, 'b': bottom},
        # plotly.js leaves out the labels that do not fit into their bar and decides again after every zoom
        uniformtext={'mode': 'hide', 'minsize': _LABEL_FONT['size']},
        hoverlabel_align='left',
        legend={'orientation': 'h', 'x': 1, 'xanchor': 'right', 'y': 1, 'yanchor': 'bottom'},
    )
    fig.update_xaxes(
        type='date',
        showgrid=True,
        range=[schedule_start, schedule_end],
        title={'text': _LABEL_KEY, 'font': {'size': 12}},
    )
    fig.update_yaxes(
        categoryorder='array',
        # plotly draws the first category at the bottom
        categoryarray=[f'Machine-{machine}' for machine in reversed(range(num_machines))],
        # a row for every machine, also for one that is not used
        range=[-0.5, num_machines - 0.5],
        automargin=True,
        ticksuffix='  ',
        showgrid=False,
        # a zoom selects a period of time
        fixedrange=True,
    )
    return fig
