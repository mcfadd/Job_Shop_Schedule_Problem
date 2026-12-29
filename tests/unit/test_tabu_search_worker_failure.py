import multiprocessing
import os
import pickle
import signal
import subprocess
import sys
import threading
import time
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest

from JSSP import FJSData, Solver
from JSSP.exception import TabuSearchWorkerException
from JSSP.solution import Solution
from JSSP.tabu_search import _workers

instance = Path(__file__).parents[2] / 'data/fjs_data/Brandimarte/Brandimarte_Mk01.fjs'
large_instance = instance.with_name('Brandimarte_Mk10.fjs')

# No test may hang, whatever the solver does. Everything here takes a few seconds at most.
TIME_LIMIT = 60

# A search that is still going on when TIME_LIMIT is over, but does not stay around forever if a test fails.
LONG_SEARCH = partial(time.sleep, 5 * TIME_LIMIT)

# The time limit needs a second thread, and forking a process with threads is a warning since Python 3.12.
pytestmark = pytest.mark.filterwarnings('ignore:.*fork:DeprecationWarning')

START_METHODS = [
    method
    for method in multiprocessing.get_all_start_methods()
    # macOS offers fork, but its system libraries do not support it
    if not (method == 'fork' and sys.platform == 'darwin')
]


def with_time_limit(function):
    """
    Calls function in a thread and fails if it does not return in time. The thread is left behind in that case.
    """
    outcome = {}

    def run():
        try:
            outcome['result'] = function()
        except BaseException as e:
            outcome['exception'] = e

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(TIME_LIMIT)
    if not outcome:
        pytest.fail(f'did not return within {TIME_LIMIT} seconds')
    if 'exception' in outcome:
        raise outcome['exception']
    return outcome['result']


@pytest.fixture(params=START_METHODS)
def start_method(request):
    previous = multiprocessing.get_start_method(allow_none=True)
    multiprocessing.set_start_method(request.param, force=True)
    yield request.param
    multiprocessing.set_start_method(previous, force=True)


"""
Initial solutions that break the worker they are given to. They are pickled, and the worker finds these classes and
functions by importing this module.
"""


class BreaksInSearch:
    """
    Runs a function in the worker when the search looks at the data of its initial solution, which it does first.
    """

    def __init__(self, function):
        self.function = function

    @property
    def data(self):
        self.function()


class BreaksWhenUnpickled:
    def __setstate__(self, state):
        raise RuntimeError('cannot be unpickled')

    def __getstate__(self):
        return {'some': 'state'}


class ResultCannotBePickled(Solution):
    def __getstate__(self):
        if multiprocessing.parent_process() is not None:
            raise RuntimeError('cannot be pickled in a worker')
        return super().__getstate__()


def raise_error():
    raise ValueError('broken on purpose')


def kill_this_process():
    # SIGKILL does not exist on Windows, where every signal ends the process at once
    os.kill(os.getpid(), 9)


def be_ready_and_die(connection):
    connection.send_bytes(pickle.dumps(('ready', None)))
    time.sleep(0.5)
    os._exit(3)


def search_from(*initial_solutions, **kwargs):
    """
    Runs a tabu search with one worker per initial solution. None stands for a normal initial solution.
    """
    solver = Solver(FJSData(instance))
    initial_solutions = [solver.solution_factory.get_solution() if s is None else s for s in initial_solutions]
    kwargs = {'num_processes': len(initial_solutions), 'initial_solutions': initial_solutions, **kwargs}
    solver.tabu_search_iter(1, **kwargs)
    return solver


def assert_fails(match, *initial_solutions):
    with pytest.raises(TabuSearchWorkerException, match=match) as exception_info:
        with_time_limit(partial(search_from, *initial_solutions))
    assert multiprocessing.active_children() == []
    return str(exception_info.value)


def test_exception_in_a_worker(start_method):
    message = assert_fails('ValueError: broken on purpose', BreaksInSearch(raise_error), BreaksInSearch(LONG_SEARCH))

    assert 'Traceback (most recent call last)' in message
    assert 'in raise_error' in message, 'the traceback has to show where it happened'


def test_failure_of_the_last_worker(start_method):
    # the results of the others do not hide it
    assert_fails('broken on purpose', None, None, BreaksInSearch(raise_error))


def test_exit_without_a_word(start_method):
    assert_fails('exit code 3 ', BreaksInSearch(LONG_SEARCH), BreaksInSearch(partial(os._exit, 3)))


def test_killed_worker(start_method):
    exitcode = 9 if sys.platform == 'win32' else -9
    assert_fails(f'exit code {exitcode} ', BreaksInSearch(LONG_SEARCH), BreaksInSearch(kill_this_process))


def test_sys_exit_in_a_worker(start_method):
    assert_fails('SystemExit: 3', BreaksInSearch(partial(sys.exit, 3)))


def test_worker_that_does_not_get_to_its_search(start_method):
    assert_fails('RuntimeError: cannot be unpickled', BreaksInSearch(LONG_SEARCH), BreaksWhenUnpickled())


def test_worker_that_dies_before_it_is_ready(start_method, monkeypatch):
    # os._exit takes the connection for an exit code and fails, just like a worker whose main module cannot be imported
    monkeypatch.setattr(_workers, '_run_worker', os._exit)
    assert_fails('exit code 1 ', None)


def test_worker_that_dies_while_it_gets_its_agent(start_method, monkeypatch):
    # an agent that does not fit into the buffer of the pipe
    monkeypatch.setattr(_workers, '_run_worker', be_ready_and_die)
    solution = Solver(FJSData(large_instance)).solution_factory.get_solution()
    assert_fails('exit code 3 ', solution)


def test_result_that_cannot_be_pickled(start_method):
    solution = Solver(FJSData(instance)).solution_factory.get_solution()
    assert_fails('cannot be pickled in a worker', ResultCannotBePickled(solution.data, solution.operation_2d_array))


def test_agent_that_cannot_be_pickled(start_method):
    with pytest.raises((pickle.PicklingError, AttributeError)):
        with_time_limit(partial(search_from, BreaksInSearch(LONG_SEARCH), BreaksInSearch(lambda: None)))
    assert multiprocessing.active_children() == []


def test_worker_that_cannot_be_started(monkeypatch):
    start = multiprocessing.Process.start

    def start_only_one(process):
        if multiprocessing.active_children():
            raise OSError('out of processes')
        start(process)

    monkeypatch.setattr(multiprocessing.Process, 'start', start_only_one)
    with pytest.raises(OSError, match='out of processes'):
        with_time_limit(partial(search_from, BreaksInSearch(LONG_SEARCH), None))

    # the first worker was running already
    assert multiprocessing.active_children() == []


def test_interrupted_while_waiting(start_method, monkeypatch):
    def interrupt(_):
        raise KeyboardInterrupt

    monkeypatch.setattr(_workers, 'time', SimpleNamespace(sleep=interrupt))
    with pytest.raises(KeyboardInterrupt):
        with_time_limit(partial(search_from, BreaksInSearch(LONG_SEARCH), BreaksInSearch(LONG_SEARCH)))

    assert multiprocessing.active_children() == []


def test_failure_leaves_the_last_results_alone():
    solver = with_time_limit(partial(search_from, None))
    solution, ts_agent_list = solver.solution, solver.ts_agent_list

    with pytest.raises(TabuSearchWorkerException):
        with_time_limit(partial(solver.tabu_search_iter, 1, initial_solutions=[BreaksInSearch(raise_error)]))

    assert solver.solution is solution
    assert solver.ts_agent_list is ts_agent_list


def test_no_process_is_left_after_a_successful_search(start_method):
    solver = with_time_limit(partial(search_from, None, None))

    assert len(solver.ts_agent_list) == 2
    assert multiprocessing.active_children() == []


class SlowSolution(Solution):
    """
    Solution that takes its time in a worker.
    """

    @property
    def data(self):
        if multiprocessing.parent_process() is not None:
            time.sleep(0.5)
        return self._data

    @data.setter
    def data(self, data):
        self._data = data


def test_results_are_in_the_order_of_the_initial_solutions():
    # Not in the order in which the workers finish. Solutions of the same quality would otherwise win by chance.
    solver = Solver(FJSData(instance))
    solutions = [solver.solution_factory.get_solution() for _ in range(3)]
    solutions[0] = SlowSolution(solutions[0].data, solutions[0].operation_2d_array)

    with_time_limit(partial(solver.tabu_search_iter, 0, num_processes=3, initial_solutions=solutions))

    assert [ts_agent.initial_solution for ts_agent in solver.ts_agent_list] == solutions


"""
The race between a worker that sends its result and exits, and the parent that looks for both
"""


class SmallAgent:
    """
    Agent with a result that fits into the buffer of a pipe, so that the worker can exit before anybody reads it.
    """

    def __init__(self, function=None):
        self.function = function

    def start(self):
        if self.function is not None:
            self.function()
        self.function = None
        self.is_done = True


def test_result_of_a_worker_that_is_gone(start_method):
    def run():
        with _workers.start_workers([SmallAgent(), SmallAgent()]) as workers:
            for process, _ in workers:
                process.join()
                assert process.exitcode == 0
            return _workers.collect_results(workers, lambda: None)

    assert [ts_agent.is_done for ts_agent in with_time_limit(run)] == [True, True]


class ScriptedWorker:
    """
    Stands in for the process and for the pipe of a worker which sends its result and exits after a number of looks.
    """

    pid = 1

    def __init__(self, looks, message):
        self.looks = looks
        self.message = message

    def _look(self):
        self.looks -= 1
        return self.looks < 0

    @property
    def exitcode(self):
        return 0 if self._look() else None

    def poll(self):
        return self._look() and self.message is not None

    def recv_bytes(self):
        return self.message

    def join(self, timeout=None):
        self.looks = 0


@pytest.mark.parametrize('looks', range(6))
def test_worker_that_exits_between_two_looks(looks, monkeypatch):
    monkeypatch.setattr(_workers, '_POLL_INTERVAL', 0)

    def collect_from(worker):
        return with_time_limit(partial(_workers.collect_results, [(worker, worker)], lambda: None))

    assert collect_from(ScriptedWorker(looks, message=pickle.dumps(('result', None)))) == ['result']

    with pytest.raises(TabuSearchWorkerException, match='exit code 0 '):
        collect_from(ScriptedWorker(looks, message=None))


def ignore_sigterm(path):
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    path.touch()
    LONG_SEARCH()


def test_worker_that_ignores_sigterm(start_method, monkeypatch, tmp_path):
    # a forked worker inherits the signal handlers of the application
    monkeypatch.setattr(_workers, '_EXIT_TIMEOUT', 5 * TIME_LIMIT)
    path = tmp_path / 'the worker is ready'

    def run():
        with _workers.start_workers([SmallAgent(partial(ignore_sigterm, path))]):
            while not path.exists():
                time.sleep(0.01)
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        with_time_limit(run)
    assert multiprocessing.active_children() == []


def test_worker_that_gets_ctrl_c_first(start_method):
    # the main process gets it too and decides what happens
    def run():
        with _workers.start_workers([SmallAgent(partial(signal.raise_signal, signal.SIGINT))]) as workers:
            return _workers.collect_results(workers, lambda: None)

    assert with_time_limit(run)[0].is_done


def keep_process_alive():
    # Threads inherit daemon, and a forked worker comes from the daemon thread of with_time_limit.
    threading.Thread(target=LONG_SEARCH, daemon=False).start()


def test_worker_that_does_not_exit(start_method, monkeypatch):
    # it has sent its result, but the interpreter waits for the thread before it exits
    monkeypatch.setattr(_workers, '_EXIT_TIMEOUT', 0.5)

    def run():
        with _workers.start_workers([SmallAgent(keep_process_alive)]) as workers:
            return _workers.collect_results(workers, lambda: None), workers[0][0]

    (ts_agent,), process = with_time_limit(run)
    assert ts_agent.is_done
    assert process.exitcode != 0, 'the worker exited by itself'
    assert multiprocessing.active_children() == []


"""
Scripts, because these cases depend on the main module and the main thread
"""


def run_script(tmp_path, source):
    script = tmp_path / 'solve.py'
    script.write_text(source)
    return subprocess.run([sys.executable, script], capture_output=True, text=True, timeout=TIME_LIMIT)


def test_script_without_main_guard(tmp_path):
    # With a large instance, because on Windows the parent hung only if the worker did not read all that it was sent.
    result = run_script(
        tmp_path,
        f"""
import multiprocessing

from JSSP import FJSData, Solver

multiprocessing.set_start_method('spawn', force=True)
Solver(FJSData({str(large_instance)!r})).tabu_search_iter(1, num_processes=1)
""",
    )
    assert result.returncode == 1
    assert 'TabuSearchWorkerException' in result.stderr
    # python explains the mistake
    assert "if __name__ == '__main__':" in result.stderr


def test_main_process_that_exits_while_a_worker_starts(start_method, tmp_path):
    # This returns when nobody has the other end of stdout and stderr any more, and the worker has it too.
    result = run_script(
        tmp_path,
        f"""
import multiprocessing
import os

from JSSP.tabu_search import _workers

if __name__ == '__main__':
    multiprocessing.set_start_method({start_method!r})
    connection, connection_of_worker = multiprocessing.Pipe()
    multiprocessing.Process(target=_workers._run_worker, args=(connection_of_worker,)).start()
    connection.recv_bytes()
    os._exit(0)
""",
    )
    assert (result.returncode, result.stderr) == (0, '')


def test_interrupted_script(tmp_path):
    # _thread.interrupt_main does what Ctrl-C does, but only to this process and not to its workers
    result = run_script(
        tmp_path,
        f"""
import _thread
import multiprocessing
import threading
import time

from JSSP import FJSData, Solver


def interrupt():
    while not multiprocessing.active_children():
        time.sleep(0.1)
    time.sleep(1)
    _thread.interrupt_main()


if __name__ == '__main__':
    solver = Solver(FJSData({str(instance)!r}))
    threading.Thread(target=interrupt, daemon=True).start()
    try:
        solver.tabu_search_time({5 * TIME_LIMIT}, num_processes=1, progress_bar=True)
    except KeyboardInterrupt:
        print('interrupted, processes left:', multiprocessing.active_children())
""",
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == 'interrupted, processes left: []'
