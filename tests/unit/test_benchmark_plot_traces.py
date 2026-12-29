"""
The plots of a tabu search in a benchmark report: what they show, and that a long search stays small enough to open.
"""

from types import SimpleNamespace

import numpy as np
import pytest

from JSSP import benchmark_plotter
from JSSP.benchmark_plotter import MAX_POINTS_PER_MEAN, MAX_POINTS_PER_TRACE, _get_means, _make_ts_traces, _thin_out
from JSSP.tabu_search import TabuSearchAgent


def test_short_series_is_not_thinned_out():
    iterations, values = _thin_out([5.0, 3.0, 4.0])

    assert list(iterations) == [0, 1, 2]
    assert list(values) == [5.0, 3.0, 4.0]


def test_empty_series():
    iterations, values = _thin_out([])

    assert len(iterations) == len(values) == 0


@pytest.mark.parametrize('length', [MAX_POINTS_PER_TRACE + 1, 4321, 100_000, 1_000_003])
def test_long_series_keeps_its_extremes(length):
    # a walk with a few lowest values that are far apart, as the makespan of a search has
    values = np.cumsum(np.sin(np.arange(length) * 0.37) + np.cos(np.arange(length) * 0.011))
    values[[length // 3, length - 5]] = values.min() - 1

    iterations, kept = _thin_out(values)

    assert len(iterations) <= MAX_POINTS_PER_TRACE
    assert len(iterations) > MAX_POINTS_PER_TRACE // 2 or length < 2 * MAX_POINTS_PER_TRACE
    assert list(iterations) == sorted(set(iterations))
    assert iterations[0] == 0 and iterations[-1] == length - 1
    np.testing.assert_array_equal(kept, values[iterations])
    assert kept.max() == values.max()
    # every lowest value that is the first of its stretch, here both
    assert {length // 3, length - 5} <= set(iterations)


def test_series_can_be_a_list_of_whole_numbers():
    series = [index % 5 for index in range(3 * MAX_POINTS_PER_TRACE)]

    iterations, values = _thin_out(series)

    # a stretch has six values, so every one has a 0 and a 4
    assert set(values) == {0, 4}


@pytest.fixture
def long_search(csv_data_solution_factory):
    """An agent with the benchmark results of a search of 5000 iterations."""
    ts_agent = TabuSearchAgent(5000, False, csv_data_solution_factory.get_solution(), benchmark=True, seed=1)
    ts_agent.start()
    return ts_agent


def split(traces, number_of_searches):
    """Splits the traces of a plot into the pale values, the lines on top of them, and the markers of the makespans."""
    pale, lines = traces[:number_of_searches], traces[number_of_searches : 2 * number_of_searches]
    return pale, lines, traces[2 * number_of_searches :]


def test_traces_of_a_long_search(long_search):
    makespans, makespans_layout, evaluations, evaluations_layout, tabu_moves, tabu_moves_layout = _make_ts_traces(
        [long_search, long_search]
    )

    pale_makespans, best_so_far, (best,) = split(makespans, 2)
    pale_evaluations, mean_evaluations, _ = split(evaluations, 2)
    pale_tabu_moves, mean_tabu_moves, _ = split(tabu_moves, 2)
    for trace in [*pale_makespans, *pale_evaluations, *pale_tabu_moves]:
        assert MAX_POINTS_PER_TRACE // 2 < len(trace.x) == len(trace.y) <= MAX_POINTS_PER_TRACE
        assert trace.x[-1] == 4999
    for trace in [*mean_evaluations, *mean_tabu_moves]:
        assert len(trace.x) == len(trace.y) == MAX_POINTS_PER_MEAN
    # the marker of the best makespan lies on the values and at the last step of the line
    iteration, makespan = long_search.min_makespan_coordinates
    assert (best.x[0], best.y[0]) == (iteration, makespan)
    assert pale_makespans[0].y[list(pale_makespans[0].x).index(iteration)] == makespan == min(pale_makespans[0].y)
    assert best_so_far[0].y[list(best_so_far[0].x).index(iteration)] == makespan == best_so_far[0].y[-1]
    for layout in (makespans_layout, evaluations_layout, tabu_moves_layout):
        assert 'lowest and highest of about 5 iterations' in layout['title']
    assert 'current solution' in makespans_layout['title']
    for layout in (evaluations_layout, tabu_moves_layout):
        assert 'mean of about 50 iterations' in layout['title']


def test_traces_of_a_short_search_are_complete(benchmark_solver):
    makespans, makespans_layout, evaluations, evaluations_layout, tabu_moves, _ = _make_ts_traces(
        benchmark_solver.ts_agent_list
    )

    for traces, name in (
        (makespans, 'seed_solution_makespan_v_iter'),
        (evaluations, 'neighborhood_size_v_iter'),
        (tabu_moves, 'tabu_size_v_iter'),
    ):
        pale, lines, _ = split(traces, 2)
        for trace, ts_agent in zip(pale, benchmark_solver.ts_agent_list, strict=True):
            assert list(trace.x) == [0, 1]
            assert list(trace.y) == list(getattr(ts_agent, name))
        if traces is not makespans:
            assert [list(trace.y) for trace in lines] == [list(trace.y) for trace in pale]
    assert 'every iteration' in makespans_layout['title']
    assert evaluations_layout['title'] == 'Evaluations vs Iteration'


def make_agent(makespans, initial_makespan=None):
    """What the plots need of an agent, with the makespan of the current solution after every iteration."""
    makespans = np.asarray(makespans, dtype=float)
    initial_makespan = makespans.max() if initial_makespan is None else initial_makespan
    best = (int(makespans.argmin()), makespans.min()) if makespans.min() < initial_makespan else (0, initial_makespan)
    return SimpleNamespace(
        benchmark_iterations=len(makespans),
        seed_solution_makespan_v_iter=makespans,
        neighborhood_size_v_iter=np.arange(len(makespans)),
        tabu_size_v_iter=np.arange(len(makespans)),
        initial_solution=SimpleNamespace(makespan=initial_makespan),
        min_makespan_coordinates=best,
    )


def test_a_search_has_the_same_color_in_every_plot():
    makespans, _, evaluations, _, tabu_moves, _ = _make_ts_traces([make_agent([9, 8, 7]) for _ in range(5)])

    pale, lines, (best,) = split(makespans, 5)
    colors = [trace.line.color for trace in lines]
    assert len(set(colors)) == 5
    assert [trace.line.color for trace in pale] == list(best.marker.color) == colors
    for traces in (evaluations, tabu_moves):
        assert [trace.line.color for trace in traces] == colors + colors
    # a click in the legend hides the values and the line of a search
    assert [trace.legendgroup for trace in pale] == [trace.legendgroup for trace in lines]
    assert len({trace.legendgroup for trace in lines}) == 5
    assert [trace.name for trace in makespans if trace.showlegend is not False] == [
        *(f'TS trace {i}' for i in range(5)),
        'best makespans',
    ]


def test_line_of_the_best_makespan():
    makespans, *_ = _make_ts_traces([make_agent([9, 7, 8, 7, 5, 6, 6]), make_agent([9, 7, 5, 6], initial_makespan=6)])

    _, (falling, from_a_good_solution), (best,) = split(makespans, 2)
    # in between the line is horizontal
    assert falling.line.shape == 'hv'
    assert list(zip(falling.x, falling.y, strict=True)) == [(0, 9), (1, 7), (4, 5), (6, 5)]
    # the initial solution is the best one until iteration 2
    assert list(zip(from_a_good_solution.x, from_a_good_solution.y, strict=True)) == [(0, 6), (2, 5), (3, 5)]
    assert list(zip(best.x, best.y, strict=True)) == [(4, 5), (2, 5)]


def test_line_of_the_best_makespan_if_the_search_found_nothing_better():
    makespans, *_ = _make_ts_traces([make_agent([9, 7, 8], initial_makespan=6)])

    _, (line,), (best,) = split(makespans, 1)
    assert list(zip(line.x, line.y, strict=True)) == [(0, 6), (2, 6)]
    assert (best.x[0], best.y[0]) == (0, 6)


def test_search_of_one_iteration_can_be_seen():
    makespans, _, evaluations, _, tabu_moves, _ = _make_ts_traces([make_agent([9]), make_agent([9, 8])])

    for traces in (makespans, evaluations, tabu_moves):
        pale, lines, _ = split(traces, 2)
        for one_point, two_points in (pale, lines):
            assert len(one_point.x) == 1
            # a line needs two points
            assert one_point.mode == 'lines+markers'
            assert two_points.mode == 'lines'


@pytest.mark.parametrize('length', [0, 1, MAX_POINTS_PER_MEAN, MAX_POINTS_PER_MEAN + 1, 1234])
def test_means(length):
    series = [index % 7 for index in range(length)]

    iterations, means = _get_means(series)

    assert len(iterations) == len(means) == min(length, MAX_POINTS_PER_MEAN)
    # every stretch follows on the one before it, and its iteration is in the middle
    start = 0
    for iteration, mean in zip(iterations, means, strict=True):
        end = round(2 * iteration + 1 - start)
        assert end > start
        assert mean == pytest.approx(np.mean(series[start:end]))
        start = end
    assert start == length


def test_first_iterations_do_not_flatten_the_makespans():
    # both fall from 1000 in the first tenth of their iterations, and then stay between 200 and 210
    agents = [make_agent([1000 - 80 * i for i in range(10)] + [210 - i % 11 for i in range(n)]) for n in (90, 400)]
    # the first iteration after that tenth
    agents[0].seed_solution_makespan_v_iter[10] = 220

    *_, layout = _make_ts_traces(agents)[:2]

    lowest, highest = layout['yaxis']['range']
    assert 199 <= lowest < 200
    assert 220 < highest <= 221
    assert 'double-click' in layout['title']


def test_makespans_that_do_not_change_any_more_can_be_seen():
    _, layout, *_ = _make_ts_traces([make_agent([100, 60] + 98 * [50])])

    lowest, highest = layout['yaxis']['range']
    assert lowest < 50 < highest < 60


@pytest.mark.parametrize(
    'makespans',
    [
        pytest.param([100 - i for i in range(50)], id='falls all the time'),
        pytest.param(20 * [50], id='never changes'),
        pytest.param([100], id='one iteration'),
    ],
)
def test_all_makespans_are_shown_if_there_is_space(makespans):
    _, layout, *_ = _make_ts_traces([make_agent(makespans)])

    assert 'range' not in layout['yaxis']
    assert 'double-click' not in layout['title']


def test_report_of_a_search_without_iterations(csv_data_solution_factory, tmp_path):
    ts_agent = TabuSearchAgent(0, False, csv_data_solution_factory.get_solution(), benchmark=True)
    ts_agent.start()

    benchmark_plotter.output_benchmark_results(
        tmp_path, ts_agent_list=[ts_agent], auto_open=False, include_plotlyjs='cdn'
    )

    assert (tmp_path / 'ts_makespans.html').exists()


def test_report_of_a_long_search_is_small_and_says_what_it_shows(long_search, tmp_path):
    benchmark_plotter.output_benchmark_results(
        tmp_path, ts_agent_list=[long_search], auto_open=False, include_plotlyjs='cdn'
    )

    for name in ('ts_makespans.html', 'neighborhood_sizes.html', 'tabu_list_sizes.html'):
        # 5000 points as text would be more than this alone
        assert (tmp_path / name).stat().st_size < 150_000, name
    index = (tmp_path / 'index.html').read_text()
    assert f'at most {MAX_POINTS_PER_TRACE} points' in index
    assert 'tabu list size = 20 iterations' in index
    assert 'neighborhood wait' not in index
