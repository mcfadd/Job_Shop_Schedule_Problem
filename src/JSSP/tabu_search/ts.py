import math
import pickle
import time
import warnings
from typing import Protocol, cast

import numpy as np

from .._rng import Rng
from .._types import AnyFloat, AnyInt, DeprecatedFloat, FloatArray, IntcArray, Seed
from ..solution import Solution
from ._critical_path import CriticalPathSearch

# A search that is bounded by time makes this many seconds worth of iterations between two looks at the clock.
_SECONDS_PER_LOOK = 0.005

# A search that is bounded by iterations hands over to the interpreter after about this many operations have been
# scheduled, a few milliseconds, so that it can be interrupted. It does not use the clock for that.
_OPERATIONS_PER_CALL = 2_000_000


class _Queue(Protocol):
    """
    What start() needs of a queue. multiprocessing has several classes for them.
    """

    def put(self, obj: bytes, /) -> object: ...


def _warn_neighborhood_wait(neighborhood_wait: DeprecatedFloat | None, stacklevel: int) -> None:
    """
    Warns if the neighborhood_wait parameter is used.

    :type neighborhood_wait: float
    :param neighborhood_wait: value of the parameter, None if it was not passed

    :type stacklevel: int
    :param stacklevel: number of calls between the caller of the public function and this one

    :returns: None
    """
    if neighborhood_wait is not None:
        warnings.warn(
            'neighborhood_wait has no effect and will be removed: an iteration of the tabu search evaluates at most '
            'neighborhood_size moves, however long that takes',
            DeprecationWarning,
            stacklevel=stacklevel + 1,
        )


def _check_parameters(
    num_solutions_to_find: AnyInt,
    tabu_list_size: AnyInt,
    neighborhood_size: AnyInt,
    probability_change_machine: AnyFloat,
    reset_threshold: AnyInt,
) -> None:
    """
    Checks the parameters of a tabu search that the search itself cannot handle.

    :returns: None

    :raise: ValueError if a size is not a whole number or too small, or the probability is not in [0, 1]
    """
    for name, value, minimum in (
        ('num_solutions_to_find (num_solutions_per_process of Solver)', num_solutions_to_find, 1),
        ('tabu_list_size', tabu_list_size, 0),
        ('neighborhood_size', neighborhood_size, 1),
        ('reset_threshold', reset_threshold, 0),
    ):
        # a bool is an int, but True solutions or a tabu list of size False is a mistake
        if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
            raise ValueError(f'{name} must be a whole number, not {value!r}')
        # the search counts with C ints, and multiplies the tabu list size by up to three
        if not minimum <= value <= 500_000_000:
            raise ValueError(f'{name} must be between {minimum} and 500,000,000, not {value}')
    if not 0 <= probability_change_machine <= 1:
        raise ValueError(f'probability_change_machine must be in range [0, 1], not {probability_change_machine}')


class TabuSearchAgent:
    """
    Tabu search optimization agent.

    A solution is the machine of every operation and the order of the operations on every machine. An iteration takes
    the operations of one critical path, a longest chain of operations that wait for each other, out of the schedule
    one at a time and looks where else it could go: on its own machine, and with probability_change_machine on each
    of its other machines. Of these moves it makes the one that leaves the shortest chain through the operation, also
    if the schedule gets longer. An operation that was taken out may not be put on the machine that it was on for a
    number of iterations, neither at its old place nor at another one, which is what keeps the search from undoing its
    moves (the tabu rule).

    A move is valued from the start and end times of the schedule without the operation, not by building the
    schedule again. The neighborhood and the tabu rule follow Mastrolilli and Gambardella, "Effective neighbourhood
    functions for the flexible job shop problem", Journal of Scheduling 3(1), 2000, as later works describe them. How a
    move is valued, how long it is tabu, and the handling of setup times, forbidden pairs and tasks that share a
    sequence number are JSSP's own, see JSSP/tabu_search/_critical_path.pyx.

    The search draws its random numbers from a generator of its own, which is made from the seed when the search
    starts. With the same seed, a search that is bounded by iterations finds the same solutions again; it never looks
    at the clock.

    After start(), best_solution is the best solution and all_solutions has the num_solutions_to_find best different
    schedules that the search has seen, the best first. No schedule is in the list twice, so it is shorter if the
    search has not seen that many, for example on an instance with a single operation. The initial solution counts
    as seen. If nothing better was found, best_solution is the initial solution.

    With benchmark=True the agent also has, after start():

    - benchmark_iterations: number of iterations made
    - seed_solution_makespan_v_iter: makespan of the current solution after every iteration
    - neighborhood_size_v_iter: number of evaluations in every iteration, see neighborhood_size
    - tabu_size_v_iter: number of moves that are tabu after every iteration, i.e. pairs of an operation and a
      machine that it may not be put on
    - min_makespan_coordinates: (iteration, makespan) of the best solution, (0, its makespan) if that is the initial one

    The three series are numpy arrays with one entry per iteration, 16 bytes per iteration together.

    :type stopping_condition: float
    :param stopping_condition: either the duration in seconds or the number of iterations to search

    :type time_condition: bool
    :param time_condition: if true TS is ran for stopping_condition number of seconds else it is ran for stopping_condition number of iterations

    :type initial_solution: Solution
    :param initial_solution: initial solution to start the tabu search from

    :type num_solutions_to_find: int
    :param num_solutions_to_find: number of best solutions to find

    :type tabu_list_size: int
    :param tabu_list_size: tabu tenure: number of iterations for which an operation may not be put back on a machine
        that it was taken from. While the search does not improve the tenure is two and three times as long, see
        reset_threshold.

    :type neighborhood_size: int
    :param neighborhood_size: most evaluations in an iteration. Taking an operation of the critical path out of the
        schedule is one evaluation, every position that is valued for it is another one. If the limit is reached, the
        rest of the critical path is not looked at in that iteration. 1 is treated as 2.

    :type neighborhood_wait: float
    :param neighborhood_wait: deprecated and without effect, it was the time limit for generating a neighborhood

    :type probability_change_machine: float
    :param probability_change_machine: probability that another machine of an operation is looked at when the
        operation is taken out, must be in range [0, 1]. Its own machine always is. With 0 every operation stays on
        its machine.

    :type reset_threshold: int
    :param reset_threshold: number of iterations without a new best solution after which the tabu tenure grows from
        tabu_list_size to twice, after as many again to three times tabu_list_size. Then it starts again with
        tabu_list_size, as it does when a new best solution is found. 0 keeps the tenure at tabu_list_size.

    :type benchmark: bool
    :param benchmark: if true benchmark data is gathered

    :type seed: None | int | [int] | numpy.random.SeedSequence
    :param seed: seed of the random number generator, None takes entropy from the operating system for every start

    :raise: ValueError if a parameter is out of range
    """

    def __init__(
        self,
        stopping_condition: AnyFloat,
        time_condition: bool,
        initial_solution: Solution,
        num_solutions_to_find: AnyInt = 1,
        tabu_list_size: AnyInt = 20,
        neighborhood_size: AnyInt = 300,
        neighborhood_wait: DeprecatedFloat | None = None,
        probability_change_machine: AnyFloat = 0.8,
        reset_threshold: AnyInt = 100,
        benchmark: bool = False,
        seed: Seed = None,
    ) -> None:
        """
        Initializes an instance of TabuSearchAgent.

        See help(TabuSearchAgent)
        """
        _warn_neighborhood_wait(neighborhood_wait, stacklevel=2)
        _check_parameters(
            num_solutions_to_find, tabu_list_size, neighborhood_size, probability_change_machine, reset_threshold
        )

        self.runtime: AnyFloat | None = None
        self.iterations: AnyFloat | None = None
        self.time_condition = time_condition
        if time_condition:
            self.runtime = stopping_condition
        else:
            self.iterations = stopping_condition

        self.initial_solution = initial_solution
        self.num_solutions_to_find = num_solutions_to_find
        self.tabu_list_size = tabu_list_size
        self.neighborhood_size = neighborhood_size
        self.probability_change_machine = probability_change_machine
        self.reset_threshold = reset_threshold
        self.benchmark = benchmark
        self.seed = seed

        # uninitialized ts results
        self.all_solutions: list[Solution] = []
        self.best_solution: Solution | None = None

        if benchmark:
            # uninitialized ts benchmark results, start() replaces the empty lists with arrays
            self.benchmark_iterations = 0
            self.neighborhood_size_v_iter = cast(IntcArray, [])
            self.seed_solution_makespan_v_iter = cast(FloatArray, [])
            self.tabu_size_v_iter = cast(IntcArray, [])
            self.min_makespan_coordinates: tuple[int, float] = (0, 0)

    def start(self, multi_process_queue: _Queue | None = None) -> Solution:
        """
        Starts the search for this TabuSearchAgent.

        If the multi_process_queue parameter is not None, this function attempts to push this TabuSearchAgent to the multi processing queue.

        :type multi_process_queue: multiprocessing.Queue
        :param multi_process_queue: queue to put this TabuSearchAgent into

        :rtype: Solution
        :returns: best Solution found
        """
        # a search that is bounded by iterations does not look at the clock at all
        stop_time = time.perf_counter() + cast(float, self.runtime) if self.time_condition else None
        data = self.initial_solution.data

        # Made here and not kept, so that the search is made in the worker process and the agent can be sent back from
        # there.
        search = CriticalPathSearch(
            data,
            self.initial_solution.operation_2d_array,
            Rng(self.seed),
            self.num_solutions_to_find,
            self.tabu_list_size,
            self.neighborhood_size,
            self.probability_change_machine,
            self.reset_threshold,
            count_tabu_moves=self.benchmark,
        )

        # The search runs without the interpreter lock, a number of iterations at a time, so that Ctrl-C works and a
        # time limit is kept. What it finds does not depend on these numbers.
        recorded = [(np.empty(0), np.empty(0, dtype=np.intc), np.empty(0, dtype=np.intc))]

        def run(iterations: int) -> None:
            if not self.benchmark:
                search.run(iterations)
                return
            series = np.empty(iterations), np.empty(iterations, dtype=np.intc), np.empty(iterations, dtype=np.intc)
            search.run(iterations, *series)
            recorded.append(series)

        if stop_time is not None:
            iterations = 1
            while (now := time.perf_counter()) < stop_time:
                run(iterations)
                seconds_per_iteration = max(time.perf_counter() - now, 1e-9) / iterations
                seconds = min(_SECONDS_PER_LOOK, stop_time - time.perf_counter())
                # not more than twice as many as the last time, one of them may have been unusually fast
                iterations = max(1, min(int(seconds / seconds_per_iteration), 2 * iterations))
        else:
            remaining = max(0, math.ceil(cast(float, self.iterations)))
            per_call = max(1, _OPERATIONS_PER_CALL // (search.n * max(self.neighborhood_size, 2)))
            while remaining > 0:
                run(min(remaining, per_call))
                remaining -= min(remaining, per_call)

        # The solutions are made from the operation lists like any other, so their makespans are the ones that
        # compute_machine_makespans gets. The search adds in the same order and has the same numbers.
        best_solutions_list = []
        for _, operation_2d_array, is_initial_solution in search.solutions():
            sol = self.initial_solution if is_initial_solution else Solution(data, operation_2d_array)
            sol.machine_makespans = np.asarray(sol.machine_makespans)
            best_solutions_list.append(sol)

        self.all_solutions = best_solutions_list
        self.best_solution = best_solutions_list[0]

        if self.benchmark:
            self.benchmark_iterations = search.iterations
            self.seed_solution_makespan_v_iter, self.neighborhood_size_v_iter, self.tabu_size_v_iter = (
                np.concatenate(series) for series in zip(*recorded, strict=True)
            )
            self.min_makespan_coordinates = (max(search.best_iteration, 0), search.best_makespan)

        if multi_process_queue is not None:
            # pickle results and add to Queue
            multi_process_queue.put(pickle.dumps(self, protocol=-1))

        return self.best_solution
