class InfeasibleSolutionException(Exception):
    pass


class IncompleteSolutionException(Exception):
    pass


class TabuSearchWorkerException(Exception):
    """
    Raised if a worker process of the parallel tabu search fails. The message has the traceback of the worker, or its exit
    code if it died without raising an exception.
    """
