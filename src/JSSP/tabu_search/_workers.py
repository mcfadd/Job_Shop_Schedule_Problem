"""
Runs tabu search agents in parallel, one worker process per agent.

Every worker sends its result through a pipe of its own. A queue shared by all workers would be less reliable: a worker
that is killed while it holds the lock of the queue blocks all others.
"""

import contextlib
import multiprocessing as mp
import pickle
import time
import traceback

from ..exception import TabuSearchWorkerException

# time in seconds between two looks at the workers
_POLL_INTERVAL = 0.05

# time in seconds that a worker has to exit by itself
_EXIT_TIMEOUT = 5


def _run_worker(ts_agent, connection):
    """
    Runs in the worker process. Sends (ts_agent, None) after the search or (None, traceback) if the search failed.

    :type ts_agent: TabuSearchAgent
    :param ts_agent: agent to run

    :type connection: multiprocessing.connection.Connection
    :param connection: end of the pipe to send the result to

    :returns: None
    """
    try:
        ts_agent.start()
        message = pickle.dumps((ts_agent, None), protocol=-1)
    except BaseException:
        message = pickle.dumps((None, traceback.format_exc()))
    connection.send_bytes(message)


@contextlib.contextmanager
def start_workers(ts_agents, verbose=False):
    """
    Context manager which starts a worker process for each agent.

    No worker outlives the body of the with statement. If the body raises an exception the workers are killed.

    :type ts_agents: [TabuSearchAgent]
    :param ts_agents: agents to run

    :type verbose: bool
    :param verbose: if true the process ids of the workers are printed

    :rtype: [(multiprocessing.Process, multiprocessing.connection.Connection)]
    :returns: the workers and the ends of the pipes to receive their results from
    """
    workers = []
    try:
        for ts_agent in ts_agents:
            receiver, sender = mp.Pipe(duplex=False)
            # the interpreter terminates daemon processes when it exits, in case a second Ctrl-C interrupts the cleanup
            process = mp.Process(target=_run_worker, args=(ts_agent, sender), daemon=True)
            # The worker has its own copy of the sender. The copy of this process has to be closed before the next worker
            # is forked and inherits it, because the pipe tells that a worker is gone only when all copies are closed.
            with sender:
                process.start()
            workers.append((process, receiver))
            if verbose:
                print(f'child TS process started. pid = {process.pid}')

        yield workers
    except BaseException:
        for process, _ in workers:
            # Not terminate, because a forked worker inherits the SIGTERM handler of the application, which may do
            # something else than to exit. Nothing is lost: a worker shares nothing but its pipe.
            process.kill()
        raise
    finally:
        for process, receiver in workers:
            process.join(_EXIT_TIMEOUT)
            if process.is_alive():
                # it hangs after it sent its result
                process.kill()
                process.join()
            receiver.close()


def collect_results(workers, callback, verbose=False):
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
    results = {}
    while True:
        for index, (process, receiver) in enumerate(workers):
            if index not in results:
                ts_agent = _receive_result(process, receiver)
                if ts_agent is not None:
                    results[index] = ts_agent
                    if verbose:
                        print(f'child TS process finished. pid = {process.pid}')

        if len(results) == len(workers):
            return [results[index] for index in range(len(workers))]

        callback()
        time.sleep(_POLL_INTERVAL)


def _receive_result(process, receiver):
    """
    Gets the result of a worker if there is one.

    :type process: multiprocessing.Process
    :param process: the worker

    :type receiver: multiprocessing.connection.Connection
    :param receiver: end of the pipe to receive the result from

    :rtype: TabuSearchAgent
    :returns: agent with its results, or None if the worker is still searching

    :raise: TabuSearchWorkerException if the worker failed
    """
    # The exit code has to be read before the pipe. A worker sends its result before it exits, so if the pipe of a worker
    # that was gone already is empty, there will be no result. In the opposite order, a worker that sends its result and
    # exits between the two looks would be mistaken for a dead one.
    was_running = process.exitcode is None
    message = None
    try:
        if receiver.poll():
            message = receiver.recv_bytes()
        elif was_running:
            return None
    except (EOFError, OSError):
        pass  # the other end of the pipe is closed, possibly in the middle of a message

    if message is None:
        process.join(_EXIT_TIMEOUT)
        raise TabuSearchWorkerException(
            f'A tabu search worker (pid {process.pid}) died with exit code {process.exitcode} before it had a result. '
            'If it printed a reason, that is on stderr.'
        )

    ts_agent, error = pickle.loads(message)
    if error is not None:
        raise TabuSearchWorkerException(f'A tabu search worker (pid {process.pid}) failed:\n\n{error}')
    return ts_agent
