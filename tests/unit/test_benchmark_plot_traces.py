"""
The plots of a tabu search in a benchmark report: what they show, and that a long search stays small enough to open.
"""

import numpy as np
import pytest

from JSSP import benchmark_plotter
from JSSP.benchmark_plotter import MAX_POINTS_PER_TRACE, _make_ts_traces, _thin_out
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


def test_traces_of_a_long_search(long_search):
    makespans, makespans_layout, evaluations, evaluations_layout, tabu_moves, tabu_moves_layout = _make_ts_traces(
        [long_search, long_search]
    )

    best, *traces = makespans
    assert len(traces) == len(evaluations) == len(tabu_moves) == 2
    for trace in [*traces, *evaluations, *tabu_moves]:
        assert len(trace.x) == len(trace.y) <= MAX_POINTS_PER_TRACE
        assert trace.x[-1] == 4999
    # the marker of the best makespan lies on the trace
    iteration, makespan = long_search.min_makespan_coordinates
    assert (best.x[0], best.y[0]) == (iteration, makespan)
    assert traces[0].y[list(traces[0].x).index(iteration)] == makespan == min(traces[0].y)
    for layout in (makespans_layout, evaluations_layout, tabu_moves_layout):
        assert f'at most {MAX_POINTS_PER_TRACE} points' in layout['title']


def test_traces_of_a_short_search_are_complete(benchmark_solver):
    makespans, makespans_layout, evaluations, _, tabu_moves, _ = _make_ts_traces(benchmark_solver.ts_agent_list)

    for trace, ts_agent in zip(makespans[1:], benchmark_solver.ts_agent_list, strict=True):
        assert list(trace.x) == [0, 1]
        assert list(trace.y) == list(ts_agent.seed_solution_makespan_v_iter)
    assert 'at most' not in makespans_layout['title']
    assert 'current solution' in makespans_layout['title']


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
