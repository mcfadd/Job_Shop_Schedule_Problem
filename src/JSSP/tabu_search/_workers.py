"""
Runs tabu search agents in parallel, one worker process per agent.

Every worker has a pipe of its own. A queue shared by all workers would be less reliable: a worker that is killed while it
holds the lock of the queue blocks all others.

A worker says that it is ready, gets its agent, and sends the agent back after the search. The agent is not an argument of
the process, because on Windows Process.start() writes the arguments into a pipe that it keeps open at both ends. If the
new process dies before it has read them, which is what happens if the main module has no `if __name__ == '__main__':`,
and they do not fit into the buffer of that pipe, start() never returns.
"""

import contextlib
import multiprocessing as mp
import pickle
import signal
import sys
import time
import traceback
from collections.abc import Callable, Iterator, Sequence
from multiprocessing.connection import wait
from typing import Any, TypeAlias

from ..exception import TabuSearchWorkerException
from .ts import TabuSearchAgent

# one end of a pipe, for which Windows has a class of its own
if sys.platform == 'win32':
    from multiprocessing.connection import PipeConnection as _Connection
else:
    from multiprocessing.connection import Connection as _Connection

# a worker process, and the end of its pipe that the main process has
_Worker: TypeAlias = tuple[mp.Process, _Connection]

# time in seconds between two looks at the workers
_POLL_INTERVAL = 0.05

# time in seconds that a worker has to exit by itself
_EXIT_TIMEOUT = 5


def _get_agent(connection: _Connection) -> bytes | None:
    """
    Tells the main process that this worker is ready and waits for its agent.

    :type connection: multiprocessing.connection.Connection
    :param connection: end of the pipe of the worker

    :rtype: bytes
    :returns: the pickled agent, or None if the main process is gone, e.g. because it was ended while it started workers
    """
    parent_process = mp.parent_process()
    assert parent_process is not None  # it is None only in the main process
    main_process = parent_process.sentinel
    try:
        connection.send_bytes(pickle.dumps(('ready', None)))
        # The pipe alone does not tell a forked worker that the main process is gone, because the worker has a copy of the
        # other end. It would wait forever.
        if main_process not in wait([connection, main_process]):
            return connection.recv_bytes()
    except (EOFError, ConnectionError):
        pass
    return None


def _run_worker(connection: _Connection) -> None:
    """
    Runs in the worker process. Every message it sends is a pickled tuple (result, traceback of an error or None).

    :type connection: multiprocessing.connection.Connection
    :param connection: end of the pipe of the worker

    :returns: None
    """
    # Ctrl-C in a terminal goes to all processes. The one that started this worker kills it then. If this worker reacted
    # first, its KeyboardInterrupt would arrive there as the failure of a worker.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    pickled_agent = _get_agent(connection)
    if pickled_agent is None:
        return

    try:
        ts_agent = pickle.loads(pickled_agent)
        ts_agent.start()
        message = pickle.dumps((ts_agent, None), protocol=-1)
    except BaseException:
        message = pickle.dumps((None, traceback.format_exc()))
    connection.send_bytes(message)


@contextlib.contextmanager
def start_workers(ts_agents: Sequence[TabuSearchAgent], verbose: bool = False) -> Iterator[list[_Worker]]:
    """
    Context manager which starts a worker process for each agent.

    No worker outlives the body of the with statement. If the body raises an exception the workers are killed.

    :type ts_agents: [TabuSearchAgent]
    :param ts_agents: agents to run

    :type verbose: bool
    :param verbose: if true the process ids of the workers are printed

    :rtype: [(multiprocessing.Process, multiprocessing.connection.Connection)]
    :returns: the workers and the ends of the pipes to receive their results from

    :raise: TabuSearchWorkerException if a worker failed before it was ready to search
    """
    # before the first process is started, in case an agent cannot be pickled
    pickled_agents = [pickle.dumps(ts_agent, protocol=-1) for ts_agent in ts_agents]
    workers: list[_Worker] = []
    try:
        for _ in pickled_agents:
            connection, connection_of_worker = mp.Pipe()
            # the interpreter terminates daemon processes when it exits, in case a second Ctrl-C interrupts the cleanup
            process = mp.Process(target=_run_worker, args=(connection_of_worker,), daemon=True)
            # The worker has its own copy of its end. The copy of this process has to be closed before the next worker is
            # forked and inherits it, because the pipe tells that a worker is gone only when all copies are closed.
            with connection_of_worker:
                process.start()
            workers.append((process, connection))
            if verbose:
                print(f'child TS process started. pid = {process.pid}')

        for index, _ in _receive_from_all(workers, lambda: None):
            process, connection = workers[index]
            try:
                connection.send_bytes(pickled_agents[index])
            except OSError:
                raise _worker_died(process) from None

        yield workers
    except BaseException:
        for process, _ in workers:
            # Not terminate, because a forked worker inherits the SIGTERM handler of the application, which may do
            # something else than to exit. Nothing is lost: a worker shares nothing but its pipe.
            process.kill()
        raise
    finally:
        for process, connection in workers:
            process.join(_EXIT_TIMEOUT)
            if process.is_alive():
                # it hangs after it sent its result
                process.kill()
                process.join()
            connection.close()


def collect_results(
    workers: Sequence[_Worker], callback: Callable[[], object], verbose: bool = False
) -> list[TabuSearchAgent]:
    """
    Waits for the results of all workers.

    :type workers: [(multiprocessing.Process, multiprocessing.connection.Connection)]
    :param workers: workers from start_workers

    :type callback: function
    :param callback: function without parameters that is called regularly while waiting, e.g. to show progress

    :type verbose: bool
    :param verbose: if true the process ids of the workers are printed when they finish

    :rtype: [TabuSearchAgent]
    :returns: the agents with their results in the order of the workers, no matter which one finished first

    :raise: TabuSearchWorkerException if a worker failed
    """
    results: list[Any] = [None] * len(workers)
    for index, ts_agent in _receive_from_all(workers, callback):
        results[index] = ts_agent
        if verbose:
            print(f'child TS process finished. pid = {workers[index][0].pid}')
    return results


def _receive_from_all(workers: Sequence[_Worker], callback: Callable[[], object]) -> Iterator[tuple[int, Any]]:
    """
    Waits for one message from each worker and yields them in the order in which they arrive.

    :type workers: [(multiprocessing.Process, multiprocessing.connection.Connection)]
    :param workers: workers and the ends of the pipes to receive from

    :type callback: function
    :param callback: function without parameters that is called regularly while waiting

    :rtype: iterator
    :returns: tuples (index of the worker, what it sent)

    :raise: TabuSearchWorkerException if a worker failed
    """
    waiting_for = dict(enumerate(workers))
    while True:
        for index, (process, connection) in list(waiting_for.items()):
            result = _receive(process, connection)
            if result is not None:
                del waiting_for[index]
                yield index, result

        if not waiting_for:
            return

        callback()
        time.sleep(_POLL_INTERVAL)


def _receive(process: mp.Process, connection: _Connection) -> Any:
    """
    Gets a message of a worker if there is one.

    :type process: multiprocessing.Process
    :param process: the worker

    :type connection: multiprocessing.connection.Connection
    :param connection: end of the pipe to receive from

    :returns: what the worker sent, or None if there is nothing yet

    :raise: TabuSearchWorkerException if the worker failed
    """
    # The exit code has to be read before the pipe. A worker sends its result before it exits, so if the pipe of a worker
    # that was gone already is empty, nothing will come. In the opposite order, a worker that sends its result and
    # exits between the two looks would be mistaken for a dead one.
    was_running = process.exitcode is None
    message = None
    try:
        if connection.poll():
            message = connection.recv_bytes()
        elif was_running:
            return None
    except (EOFError, OSError):
        pass  # the other end of the pipe is closed, possibly in the middle of a message

    if message is None:
        raise _worker_died(process)

    result, error = pickle.loads(message)
    if error is not None:
        raise TabuSearchWorkerException(f'A tabu search worker (pid {process.pid}) failed:\n\n{error}')
    return result


def _worker_died(process: mp.Process) -> TabuSearchWorkerException:
    """
    Returns the exception for a worker that is gone and did not say why.

    :type process: multiprocessing.Process
    :param process: the worker

    :rtype: TabuSearchWorkerException
    :returns: exception with the exit code of the worker
    """
    process.join(_EXIT_TIMEOUT)
    return TabuSearchWorkerException(
        f'A tabu search worker (pid {process.pid}) died with exit code {process.exitcode} before it had a result. '
        'If it printed a reason, that is on stderr.'
    )
