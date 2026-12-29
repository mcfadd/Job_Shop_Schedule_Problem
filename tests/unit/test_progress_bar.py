import datetime
import io
import itertools
import multiprocessing
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import progressbar
import pytest

from JSSP import FJSData, Solver, solver
from JSSP.genetic_algorithm import GeneticAlgorithmAgent
from JSSP.solution import Solution

instance = Path(__file__).parents[2] / 'data/fjs_data/Brandimarte/Brandimarte_Mk01.fjs'


class RecordingProgressBar(progressbar.ProgressBar):
    """
    Progress bar that draws into a buffer (fd) instead of stderr and remembers the values it was given.
    """

    def __init__(self, **kwargs):
        super().__init__(fd=io.StringIO(), term_width=60, **kwargs)
        self.values = []
        self.dirty = None

    def update(self, value=None, *args, **kwargs):
        self.values.append(value)
        super().update(value, *args, **kwargs)

    def finish(self, end='\n', dirty=False):
        self.dirty = dirty
        super().finish(end=end, dirty=dirty)


@pytest.fixture
def bars(monkeypatch):
    """
    Collects the progress bars that Solver shows.
    """
    created = []

    def create(**kwargs):
        created.append(RecordingProgressBar(**kwargs))
        return created[-1]

    monkeypatch.setattr(solver, 'ProgressBar', create)
    return created


@pytest.fixture
def clock(monkeypatch):
    """
    Replaces the clock of the progress bar. clock[0] is the current time.
    """
    now = [1000.0]
    monkeypatch.setattr(solver, 'monotonic', lambda: now[0])
    return now


def test_bar_follows_the_clock(bars, clock):
    with solver._progress_bar(8) as update:
        (bar,) = bars
        bar.values.clear()

        update()
        assert bar.values == [], 'no time has passed'

        # the search may be busy with something else for a while
        clock[0] += 6
        update()
        assert bar.values == [6]

        clock[0] += 0.01
        update()
        assert bar.values == [6], 'drawing the bar every time would slow down the search'

        # the search may take longer than planned
        clock[0] += 60
        update()
        clock[0] += 60
        update()
        assert bar.values == [6, 8]
        assert bar.dirty is None, 'the bar has to wait for the search'

    assert bar.dirty is False


def drawn_lengths(bar):
    return [line.count('#') for line in bar.fd.getvalue().splitlines()]


def test_every_step_is_drawn(bars, clock):
    # What the bar was told does not say what it shows, because progressbar2 can leave out updates.
    with solver._progress_bar(1) as update:
        for _ in range(8):
            clock[0] += 0.125
            update()

    empty, *steps, full = drawn_lengths(bars[0])
    assert empty == 0
    assert len(steps) == 8
    assert steps == sorted(set(steps)), 'the bar has to grow with every step'
    assert steps[-1] == full


@pytest.mark.parametrize(
    'seconds', [np.int64(2), np.float32(2), np.float64(2)], ids=lambda seconds: type(seconds).__name__
)
def test_runtime_from_numpy(bars, clock, seconds):
    with solver._progress_bar(seconds) as update:
        clock[0] += 1
        update()

    empty, half, full = drawn_lengths(bars[0])
    assert empty < half < full


def test_bar_fills_up(bars):
    with solver._progress_bar(8):
        pass
    first, *_, last = bars[0].fd.getvalue().splitlines()
    assert first.split('|')[1].strip() == ''
    assert set(last.split('|')[1]) == {'#'}


def test_bar_stops_where_it_is_when_the_search_fails(bars, clock):
    with pytest.raises(KeyboardInterrupt), solver._progress_bar(8) as update:
        clock[0] += 4
        update()
        raise KeyboardInterrupt

    assert bars[0].dirty is True
    assert bars[0].value == 4


def assert_bar_was_shown(bars, seconds):
    assert [bar.max_value for bar in bars] == [seconds]
    assert bars[0].dirty is False
    assert bars[0].value == seconds


@pytest.mark.parametrize(
    'runtime, seconds',
    [(0, 0), (0.0, 0), (0.25, 0.25), (1, 1), (1.5, 1.5), (datetime.timedelta(milliseconds=250), 0.25)],
    ids=str,
)
def test_genetic_algorithm_time(bars, runtime, seconds):
    solution = Solver(FJSData(instance)).genetic_algorithm_time(runtime, population_size=20, progress_bar=True)

    assert solution is not None
    assert_bar_was_shown(bars, seconds)


@pytest.mark.parametrize(
    'runtime, seconds', [(0, 0), (0.25, 0.25), (datetime.timedelta(milliseconds=250), 0.25)], ids=str
)
def test_tabu_search_time(bars, runtime, seconds):
    solution = Solver(FJSData(instance)).tabu_search_time(runtime, num_processes=1, progress_bar=True)

    assert solution is not None
    assert_bar_was_shown(bars, seconds)


def test_genetic_algorithm_moves_the_bar(bars, clock, monkeypatch):
    def start(self, callback=None):
        clock[0] += 900
        callback()
        assert bars[0].value == 900
        return self.initial_population[0]

    monkeypatch.setattr(solver.genetic_algorithm.GeneticAlgorithmAgent, 'start', start)
    Solver(FJSData(instance)).genetic_algorithm_time(3600, population_size=20, progress_bar=True)

    assert bars[0].value == 3600


def test_genetic_algorithm_calls_back_for_every_pair():
    factory = Solver(FJSData(instance)).solution_factory
    calls = []

    # one generation, which takes pairs out of the population until only selection_size solutions are left
    agent = GeneticAlgorithmAgent(1, [factory.get_solution() for _ in range(20)], selection_size=2)
    agent.start(callback=lambda: calls.append(None))

    assert len(calls) == 9


class WaitsForFile(Solution):
    """
    Initial solution that keeps its worker from searching until a file exists.
    """

    path = None

    @property
    def data(self):
        if multiprocessing.parent_process() is not None and self.path is not None:
            # gives up after a while, so that a bar that does not move is a failed test and not a test that hangs
            stop_time = time.monotonic() + 30
            while not self.path.exists() and time.monotonic() < stop_time:
                time.sleep(0.01)
            self.path = None
        return self._data

    @data.setter
    def data(self, data):
        self._data = data

    def __getstate__(self):
        return {**super().__getstate__(), 'path': self.path}

    def __setstate__(self, state):
        super().__setstate__(state)
        self.path = state['path']


def test_tabu_search_moves_the_bar(bars, monkeypatch, tmp_path):
    ticks = itertools.count(step=0.125)
    path = tmp_path / 'the bar has moved'

    def tick():
        now = next(ticks)
        if now == 0.375:
            path.touch()
        return now

    monkeypatch.setattr(solver, 'monotonic', tick)
    search = Solver(FJSData(instance))
    initial_solution = WaitsForFile(search.data, search.solution_factory.get_solution().operation_2d_array)
    initial_solution.path = path
    search.tabu_search_time(1, num_processes=1, initial_solutions=[initial_solution], progress_bar=True)

    # one step for every look at the worker
    assert bars[0].values[:4] == [0, 0.125, 0.25, 0.375]


def test_failing_search_ends_its_bar(bars, monkeypatch):
    def start(self, callback=None):
        raise RuntimeError('broken on purpose')

    monkeypatch.setattr(solver.genetic_algorithm.GeneticAlgorithmAgent, 'start', start)
    with pytest.raises(RuntimeError, match='broken on purpose'):
        Solver(FJSData(instance)).genetic_algorithm_time(3600, population_size=20, progress_bar=True)

    assert bars[0].dirty is True


def test_no_bar_by_default(bars):
    Solver(FJSData(instance)).genetic_algorithm_time(0.1, population_size=20)
    assert bars == []


def test_script_with_progress_bar(tmp_path):
    # Runs the way a user would, because what the bar writes and what it leaves behind when the interpreter exits
    # cannot be seen from within a test process.
    script = tmp_path / 'solve.py'
    script.write_text(f"""
import datetime

from JSSP import FJSData, Solver

if __name__ == '__main__':
    solver = Solver(FJSData({str(instance)!r}))
    solver.tabu_search_time(0.5, num_processes=1, progress_bar=True)
    solver.genetic_algorithm_time(datetime.timedelta(seconds=0.5), population_size=20, progress_bar=True)
""")
    result = subprocess.run([sys.executable, script], capture_output=True, text=True, timeout=120)

    assert result.returncode == 0, result.stderr
    assert 'Traceback' not in result.stderr
    # one finished bar per search: elapsed time instead of time left
    assert result.stderr.count('Time:') == 2
