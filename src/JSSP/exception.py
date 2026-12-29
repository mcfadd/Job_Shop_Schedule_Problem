class InfeasibleSolutionException(Exception):
    """
    Raised if a solution breaks a constraint of the instance, or if no solution was found that keeps all of them.
    """

    def __str__(self) -> str:
        # The searches reject infeasible solutions all the time, so the message is not made when the exception is raised.
        return super().__str__() or (
            'The solution is infeasible: an operation comes before one of its job with a lower sequence number, '
            'or its setup time after the previous operation on its machine is -1, which means not allowed'
        )


class IncompleteSolutionException(Exception):
    """
    Raised if a solution does not have as many operations as the instance has tasks.
    """


class UnsupportedFileTypeException(UserWarning, ValueError):
    """
    Raised if an input file has another extension than .csv or .xlsx.

    It is a UserWarning too, because that is what older versions raised.
    """


class NoBenchmarkResultsException(UserWarning, RuntimeError):
    """
    Raised if there are no benchmark results to show, e.g. because no search ran with benchmark=True.

    It is a UserWarning too, because that is what older versions raised.
    """


class TabuSearchWorkerException(Exception):
    """
    Raised if a worker process of the parallel tabu search fails. The message has the traceback of the worker, or its exit
    code if it died without raising an exception.
    """
