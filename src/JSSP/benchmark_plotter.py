import datetime
import statistics
import webbrowser
from pathlib import Path

import numpy as np
import plotly.graph_objs as go
from jinja2 import Environment, PackageLoader
from plotly.offline import iplot, plot

from .exception import NoBenchmarkResultsException
from .util import check_include_plotlyjs

template_env = Environment(loader=PackageLoader('JSSP', 'templates'), autoescape=True)

benchmark_template = 'benchmark.html'

# Most points of the trace of a tabu search in a plot. A search makes tens of thousands of iterations per second, and a
# plot with millions of points takes a browser minutes to open, if it opens.
MAX_POINTS_PER_TRACE = 2000


def _select_agents(ts_agent_list, ga_agent):
    """
    Selects the agents that have benchmark results.

    :type ts_agent_list: [TabuSearchAgent]
    :param ts_agent_list: list of TabuSearchAgent instances, or None

    :type ga_agent: GeneticAlgorithmAgent
    :param ga_agent: GeneticAlgorithmAgent instance, or None

    :rtype: ([TabuSearchAgent], GeneticAlgorithmAgent)
    :returns: the parameters, with None for an algorithm that has no benchmark results

    :raise: NoBenchmarkResultsException if neither algorithm has benchmark results
    """

    def get_reason_against(agents):
        # Solver keeps the agent of a genetic algorithm that was interrupted, e.g. by Ctrl-C in a notebook
        if not agents or any(agent.best_solution is None for agent in agents):
            return 'has not finished a run'
        if not all(agent.benchmark for agent in agents):
            return 'ran with benchmark=False'
        return None

    ts_reason = get_reason_against(ts_agent_list)
    ga_reason = get_reason_against(None if ga_agent is None else [ga_agent])
    if ts_reason and ga_reason:
        raise NoBenchmarkResultsException(
            f'There are no benchmark results to show: tabu search {ts_reason}, the genetic algorithm {ga_reason}. '
            'Run one of them with benchmark=True first.'
        )
    return None if ts_reason else ts_agent_list, None if ga_reason else ga_agent


def iplot_benchmark_results(ts_agent_list=None, ga_agent=None):
    """
    Plots the benchmark results in an ipython notebook.

    :type ts_agent_list: [TabuSearchAgent]
    :param ts_agent_list: list of TabuSearchAgent instances to plot the benchmark results for

    :type ga_agent: GeneticAlgorithmAgent
    :param ga_agent: GeneticAlgorithmAgent to plot the results for

    :returns: None

    :raise: NoBenchmarkResultsException if neither algorithm has benchmark results
    """
    ts_agent_list, ga_agent = _select_agents(ts_agent_list, ga_agent)

    if ts_agent_list is not None:
        best_makespans_per_ts_agent = []
        iterations_per_ts_agent = []
        for ts_agent in ts_agent_list:
            best_makespans_per_ts_agent.append(ts_agent.min_makespan_coordinates[1])
            iterations_per_ts_agent.append(ts_agent.benchmark_iterations)

        # create traces for plots
        makespans_traces, makespans_layout, nh_sizes_traces, nh_sizes_layout, tl_sizes_traces, tl_sizes_layout = (
            _make_ts_traces(ts_agent_list)
        )

        # create plots
        iplot(dict(data=makespans_traces, layout=makespans_layout))
        iplot(dict(data=nh_sizes_traces, layout=nh_sizes_layout))
        iplot(dict(data=tl_sizes_traces, layout=tl_sizes_layout))
        best_solution = min([ts_agent.best_solution for ts_agent in ts_agent_list])
        iplot(best_solution.create_gantt_chart_figure(continuous=True))

    if ga_agent is not None:
        # create traces for plot
        makespans_traces, makespans_layout = _make_ga_traces(ga_agent)

        # create plot
        iplot(dict(data=makespans_traces, layout=makespans_layout))
        iplot(ga_agent.best_solution.create_gantt_chart_figure(continuous=True))


def output_benchmark_results(
    output_dir, ts_agent_list=None, ga_agent=None, title=None, auto_open=True, include_plotlyjs=True
):
    """
    Outputs html files containing benchmark results in the output directory specified.

    :type ts_agent_list: [TabuSearchAgent]
    :param ts_agent_list: list of TabuSearchAgent instances to output the benchmark results for

    :type ga_agent: GeneticAlgorithmAgent
    :param ga_agent: GeneticAlgorithmAgent instance to output the benchmark results for

    :type output_dir: Path | str
    :param output_dir: path to the output directory to place the html files into

    :type title: str
    :param title: name of the benchmark run, default to current datetime

    :type auto_open: bool
    :param auto_open: if true the benchmark output is automatically opened in a browser

    :type include_plotlyjs: bool | str
    :param include_plotlyjs: True, 'cdn' or 'directory', see Solver.output_benchmark_results

    :returns: None

    :raise: NoBenchmarkResultsException if neither algorithm has benchmark results
    :raise: ValueError if include_plotlyjs has another value
    """
    check_include_plotlyjs(include_plotlyjs)
    ts_agent_list, ga_agent = _select_agents(ts_agent_list, ga_agent)

    if title is None:
        title = 'Benchmark Run {}'.format(datetime.datetime.now().strftime('%Y-%m-%d %H:%M'))

    output_dir = Path(output_dir)

    if not output_dir.exists():
        output_dir.mkdir(parents=True)

    def compute_stats(lst):
        return {
            'min': round(min(lst)),
            'median': round(statistics.median(lst)),
            'max': round(max(lst)),
            'std': round(statistics.stdev(lst)) if len(lst) > 1 else 0,
            'var': round(statistics.variance(lst)) if len(lst) > 1 else 0,
            'mean': round(statistics.mean(lst)),
        }

    # tabu search results
    if ts_agent_list is not None:
        _create_ts_plots(ts_agent_list, output_dir, include_plotlyjs)
        ts_result_makespans = []
        ts_initial_makespans = []
        ts_iterations = []
        for ts_agent in ts_agent_list:
            ts_result_makespans.append(ts_agent.best_solution.makespan)
            ts_initial_makespans.append(ts_agent.initial_solution.makespan)
            ts_iterations.append(ts_agent.benchmark_iterations)

        ts_result_makespans_stats = compute_stats(ts_result_makespans)
        ts_initial_makespans_stats = compute_stats(ts_initial_makespans)
        ts_iterations_stats = compute_stats(ts_iterations)

    else:
        ts_result_makespans_stats = None
        ts_initial_makespans_stats = None
        ts_iterations_stats = None

    # genetic algorithm results
    if ga_agent is not None:
        _create_ga_plots(ga_agent, output_dir, include_plotlyjs)
        ga_initial_makespans = [sol.makespan for sol in ga_agent.initial_population]
        ga_result_makespans = [sol.makespan for sol in ga_agent.result_population]

        ga_initial_makespans_stats = compute_stats(ga_initial_makespans)
        ga_result_makespans_stats = compute_stats(ga_result_makespans)

    else:
        ga_initial_makespans_stats = None
        ga_result_makespans_stats = None

    # render template
    template = template_env.get_template(benchmark_template)
    rendered_template = template.render(
        title=title,
        ts_agent_list=ts_agent_list,
        ts_initial_makespans_stats=ts_initial_makespans_stats,
        ts_result_makespans_stats=ts_result_makespans_stats,
        iterations_per_ts_agent_stats=ts_iterations_stats,
        max_points_per_ts_trace=MAX_POINTS_PER_TRACE,
        ga_agent=ga_agent,
        ga_initial_makespans_stats=ga_initial_makespans_stats,
        ga_result_makespans_stats=ga_result_makespans_stats,
    )

    # create index.html in the encoding that the template declares
    with open(output_dir / 'index.html', 'w', encoding='utf-8') as output_file:
        output_file.write(rendered_template)

    if auto_open:
        webbrowser.open((output_dir.resolve() / 'index.html').as_uri())


def _create_ts_plots(ts_agent_list, output_directory, include_plotlyjs):
    """
    Formats TS benchmark results in an html file & creates plots (html files).

    :type ts_agent_list: [TabuSearchAgent]
    :param ts_agent_list: list of TabuSearchAgent instances to output the benchmark results for

    :type output_directory: Path
    :param output_directory: path to the directory to place the html files containing plots into

    :type include_plotlyjs: bool | str
    :param include_plotlyjs: True, 'cdn' or 'directory', see Solver.output_benchmark_results

    :rtype: str
    :returns: html containing benchmark results
    """

    # create traces for plots
    makespans_traces, makespans_layout, nh_sizes_traces, nh_sizes_layout, tl_sizes_traces, tl_sizes_layout = (
        _make_ts_traces(ts_agent_list)
    )

    # create plots
    plot(
        dict(data=makespans_traces, layout=makespans_layout),
        filename=str(output_directory / 'ts_makespans.html'),
        auto_open=False,
        include_plotlyjs=include_plotlyjs,
    )
    plot(
        dict(data=nh_sizes_traces, layout=nh_sizes_layout),
        filename=str(output_directory / 'neighborhood_sizes.html'),
        auto_open=False,
        include_plotlyjs=include_plotlyjs,
    )
    plot(
        dict(data=tl_sizes_traces, layout=tl_sizes_layout),
        filename=str(output_directory / 'tabu_list_sizes.html'),
        auto_open=False,
        include_plotlyjs=include_plotlyjs,
    )

    # create schedule
    best_solution = min([ts_agent.best_solution for ts_agent in ts_agent_list])
    best_solution.create_schedule_xlsx_file(str(output_directory / 'ts_schedule'), continuous=True)
    plot(
        best_solution.create_gantt_chart_figure(continuous=True),
        filename=str(output_directory / 'ts_gantt_chart.html'),
        auto_open=False,
        include_plotlyjs=include_plotlyjs,
    )


def _create_ga_plots(ga_agent, output_directory, include_plotlyjs):
    """
    Formats GA benchmark results in an html file & creates plots (html files).

    :type ga_agent: GeneticAlgorithmAgent
    :param ga_agent: GeneticAlgorithmAgent instance to output the benchmark results for

    :type output_directory: Path
    :param output_directory: path to the directory to place the html files containing plots

    :type include_plotlyjs: bool | str
    :param include_plotlyjs: True, 'cdn' or 'directory', see Solver.output_benchmark_results

    :rtype: str
    :returns: html containing benchmark results
    """

    # create trace for plot
    makespans_traces, makespans_layout = _make_ga_traces(ga_agent)

    # create plot
    plot(
        dict(data=makespans_traces, layout=makespans_layout),
        filename=str(output_directory / 'ga_makespans.html'),
        auto_open=False,
        include_plotlyjs=include_plotlyjs,
    )

    # create schedule
    ga_agent.best_solution.create_schedule_xlsx_file(str(output_directory / 'ga_schedule'), continuous=True)
    plot(
        ga_agent.best_solution.create_gantt_chart_figure(continuous=True),
        filename=str(output_directory / 'ga_gantt_chart.html'),
        auto_open=False,
        include_plotlyjs=include_plotlyjs,
    )


def _make_ts_traces(ts_agent_list):
    """
    Makes and returns traces and layouts of the benchmark results of the TabuSearchAgent instances in ts_agent_list.

    :type ts_agent_list: [TabuSearchAgent]
    :param ts_agent_list: list of TabuSearchAgent instances to make traces and layouts for

    :rtype: [trace, layout]
    :returns: list of traces and layouts
    """
    # create traces for plots
    makespans_traces = [
        go.Scatter(
            x=[ts_agent.min_makespan_coordinates[0] for ts_agent in ts_agent_list],
            y=[ts_agent.min_makespan_coordinates[1] for ts_agent in ts_agent_list],
            mode='markers',
            name='best makespans',
        )
    ]

    nh_sizes_traces = []
    tl_sizes_traces = []
    thinned_out = False

    for i, ts_agent in enumerate(ts_agent_list):
        for traces, series in (
            (makespans_traces, ts_agent.seed_solution_makespan_v_iter),
            (nh_sizes_traces, ts_agent.neighborhood_size_v_iter),
            (tl_sizes_traces, ts_agent.tabu_size_v_iter),
        ):
            iterations, values = _thin_out(series)
            thinned_out = thinned_out or len(iterations) < len(series)
            traces.append(go.Scatter(x=iterations, y=values, name=f'TS trace {i}'))

    # create layouts for plots
    note = (
        f'<br><sub>a trace has at most {MAX_POINTS_PER_TRACE} points: of every stretch of iterations '
        'its lowest and its highest value</sub>'
        if thinned_out
        else ''
    )
    makespans_layout = dict(
        title='Makespan of the current solution vs Iteration' + note,
        xaxis=dict(title='Iteration'),
        yaxis=dict(title='Makespans (minutes)'),
    )
    nh_sizes_layout = dict(
        title='Evaluations vs Iteration' + note,
        xaxis=dict(title='Iteration'),
        yaxis=dict(title='Evaluations in the iteration (at most neighborhood size)'),
    )
    tl_sizes_layout = dict(
        title='Tabu moves vs Iteration' + note,
        xaxis=dict(title='Iteration'),
        yaxis=dict(title='Moves that are tabu after the iteration'),
    )

    return makespans_traces, makespans_layout, nh_sizes_traces, nh_sizes_layout, tl_sizes_traces, tl_sizes_layout


def _thin_out(series, max_points=MAX_POINTS_PER_TRACE):
    """
    Picks the points of a series to plot, if it has more than max_points.

    The series is cut into stretches of the same length. Of every stretch the first lowest and the first highest value
    are kept, so that the plot shows every minimum and how far the values spread, and so are the first and the last
    value of the series.

    :type series: sequence
    :param series: one value per iteration

    :type max_points: int
    :param max_points: most points to keep

    :rtype: (nparray, nparray)
    :returns: the iterations that are kept, counted from 0, and their values
    """
    values = np.asarray(series)
    if len(values) <= max_points:
        return np.arange(len(values)), values

    kept = {0, len(values) - 1}
    edges = np.linspace(0, len(values), max(1, (max_points - 2) // 2) + 1).astype(np.int64)
    for start, end in zip(edges[:-1], edges[1:], strict=True):
        kept.add(start + int(np.argmin(values[start:end])))
        kept.add(start + int(np.argmax(values[start:end])))
    iterations = np.array(sorted(kept))
    return iterations, values[iterations]


def _make_ga_traces(ga_agent):
    """
    Makes and returns traces and layouts of the benchmark results of ga_agent.

    :type ga_agent: GeneticAlgorithmAgent
    :param ga_agent: GeneticAlgorithmAgent instance to make traces and layouts for

    :rtype: (trace, layout)
    :returns: tuple containing (trace, layout)
    """
    # create traces for plot
    makespans_traces = [
        go.Scatter(
            x=[ga_agent.min_makespan_coordinates[0]],
            y=[ga_agent.min_makespan_coordinates[1]],
            mode='markers',
            name='best makespan',
        ),
        go.Scatter(
            x=list(range(ga_agent.benchmark_iterations)),
            y=ga_agent.best_solution_makespan_v_iter,
            name='Best makespan trace',
        ),
        go.Scatter(
            x=list(range(ga_agent.benchmark_iterations)),
            y=ga_agent.avg_population_makespan_v_iter,
            name='Avg population makespan',
        ),
    ]

    # create layouts for plot
    makespans_layout = dict(
        title='Makespans vs Iterations', xaxis=dict(title='Iteration'), yaxis=dict(title='Makespans (minutes)')
    )

    return makespans_traces, makespans_layout
