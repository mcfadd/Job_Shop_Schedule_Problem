import datetime
import io
import subprocess
import sys
from pathlib import Path

import progressbar
import pytest

from JSSP import FJSData, Solver, solver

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
    if seconds:
        # drawn at least once between the empty and the full bar
        assert len(bars[0].values) > 2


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
