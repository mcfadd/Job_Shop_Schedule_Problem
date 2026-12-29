import contextlib
import datetime
from collections.abc import Callable, Iterator
from time import monotonic
from typing import cast

from progressbar import ETA, Bar, ProgressBar

from . import benchmark_plotter, genetic_algorithm, tabu_search
from ._types import AnyFloat, AnyInt, DeprecatedFloat, IncludePlotlyjs, Seed, StrPath
from .data import Data
from .genetic_algorithm.ga import GASelectionEnum, SelectionFunction
from .solution import Solution, SolutionFactory
from .tabu_search._workers import collect_results, start_workers
from .util import get_seed_sequence, get_seed_to_repeat


@contextlib.contextmanager
def _progress_bar(seconds: AnyFloat | None) -> Iterator[Callable[[], None]]:
    """
    Context manager which shows a progress bar on stderr that fills up in the given number of seconds.

    The bar ends with the body of the with statement. If the body takes longer than expected the bar waits for it, and if
    the body raises an exception the bar stops where it is.

    The bar has no thread or process of its own. The body has to call the function it is given every now and then, which
    draws the bar if it is time to do so. A process takes about as long to start as a short search runs, and a thread
    slows down the genetic algorithm, which has to hand over the interpreter lock every time the bar is drawn.

    :type seconds: float
    :param seconds: time it takes the bar to fill up in seconds, None shows no bar

    :rtype: function
    :returns: function without parameters that draws the bar if needed
    """
    if seconds is None:
        yield lambda: None
        return

    # progressbar2 does not understand all types of numbers that work as a runtime, e.g. those of numpy
    seconds = max(0.0, float(seconds))
    # about 20 steps, but not more than 10 and not less than one per second
    interval = min(max(seconds / 20, 0.1), 1)
    bar = ProgressBar(widgets=[Bar(), ' ', ETA()], max_value=seconds).start()
    start_time = last_time = monotonic()

    def update() -> None:
        nonlocal last_time
        now = monotonic()
        is_full = last_time - start_time >= seconds
        if not is_full and now - last_time >= interval:
            last_time = now
            # not forced, progressbar2 leaves out every update that is less than one whole second after the last one
            bar.update(min(now - start_time, seconds), force=True)

    try:
        yield update
    except BaseException:
        bar.finish(dirty=True)
        raise
    bar.finish()


class Solver:
    """
    The main solver class which calls tabu search and/or the genetic algorithm.

    **Random numbers.** Every search draws from random number generators of its own, which it makes from its seed
    parameter. The global states of random and numpy.random are neither used nor changed.

    The attribute seed has the seed of the last search, also if that was drawn from the operating system because none
    was given. Passing it to the same method with the same parameters repeats a search that is bounded by iterations,
    whether that had a seed or not: it returns the same solution, on every platform and for every way of starting the
    worker processes. These are the limits:

    - A search that runs for a certain time (tabu_search_time, genetic_algorithm_time) cannot be repeated. How far it
      gets depends on the speed and the load of the machine.
    - Initial solutions or a population that are passed in have to be the same, and a selection method of your own has
      to make the same choices.
    - Another version of JSSP may give another result for the same seed.

    solution_factory is not part of a search. It has a generator of its own, which is seeded by the operating system.

    :type data: Data
    :param data: JSSP instance data
    """

    def __init__(self, data: Data) -> None:
        """
        Initializes an instance of Solver.
        """
        self.data = data
        self.solution: Solution | None = None
        self.ts_agent_list: list[tabu_search.TabuSearchAgent] | None = None
        self.ga_agent: genetic_algorithm.GeneticAlgorithmAgent | None = None
        self.seed: Seed = None
        self.solution_factory = SolutionFactory(data)

    def tabu_search_time(
        self,
        runtime: AnyFloat | datetime.timedelta,
        num_solutions_per_process: AnyInt = 1,
        num_processes: AnyInt = 4,
        tabu_list_size: AnyInt = 20,
        neighborhood_size: AnyInt = 300,
        neighborhood_wait: DeprecatedFloat | None = None,
        probability_change_machine: AnyFloat = 0.8,
        reset_threshold: AnyInt = 100,
        initial_solutions: list[Solution] | None = None,
        benchmark: bool = False,
        verbose: bool = False,
        progress_bar: bool = False,
        seed: Seed = None,
    ) -> Solution:
        """
        Performs parallel tabu search for a certain number of seconds.

        First the function generates random initial solutions if the initial_solutions parameter is None,
        then it forks/spawns num_processes of child processes to run tabu search in parallel.

        The parent process waits for the child processes to finish, then collects their results and updates self.solution.

        :type runtime: float | datetime.timedelta
        :param runtime: either the number of seconds or timedelta that tabu search should run for

        :type num_solutions_per_process: int
        :param num_solutions_per_process: number of best solutions that one tabu search process should gather. They
            are different schedules, and fewer if a search has not seen that many, see TabuSearchAgent.

        :type num_processes: int
        :param num_processes: number of processes to run tabu search in parallel

        :type tabu_list_size: int
        :param tabu_list_size: tabu tenure: number of iterations for which an operation may not be put back on a
            machine that it left, see TabuSearchAgent

        :type neighborhood_size: int
        :param neighborhood_size: most evaluations of a move in an iteration, see TabuSearchAgent

        :type neighborhood_wait: float
        :param neighborhood_wait: deprecated and without effect, it was the time limit for generating a neighborhood

        :type probability_change_machine: float
        :param probability_change_machine: probability that another machine of an operation is looked at when the
            operation is moved, must be in range [0, 1]

        :type reset_threshold: int
        :param reset_threshold: number of iterations without a new best solution after which the tabu tenure grows,
            see TabuSearchAgent

        :type initial_solutions: [Solution]
        :param initial_solutions: initial solutions to start the tabu searches from

        :type benchmark: bool
        :param benchmark: if true benchmark data is gathered (e.g. # of iterations, makespans, etc.)

        :type verbose: bool
        :param verbose: if true runs in verbose mode

        :type progress_bar: bool
        :param progress_bar: if true a progress bar is shown on stderr

        :type seed: None | int | [int] | numpy.random.SeedSequence
        :param seed: seed of the random number generators, None takes entropy from the operating system. A search that
            runs for a certain time gets as far as the machine lets it, so the same seed does not give the same result.

        :rtype: Solution
        :returns: best solution found

        :raise: TabuSearchWorkerException if one of the processes failed
        :raise: ValueError if a parameter of the search is out of range
        """
        tabu_search.ts._warn_neighborhood_wait(neighborhood_wait, stacklevel=2)
        runtime_seconds: AnyFloat
        if isinstance(runtime, datetime.timedelta):
            runtime_seconds = runtime.total_seconds()
        else:
            runtime_seconds = runtime

        return self._tabu_search(
            runtime_seconds,
            time_condition=True,
            num_solutions_per_process=num_solutions_per_process,
            num_processes=num_processes,
            tabu_list_size=tabu_list_size,
            neighborhood_size=neighborhood_size,
            probability_change_machine=probability_change_machine,
            reset_threshold=reset_threshold,
            initial_solutions=initial_solutions,
            benchmark=benchmark,
            verbose=verbose,
            progress_bar=progress_bar,
            seed=seed,
        )

    def tabu_search_iter(
        self,
        iterations: AnyFloat,
        num_solutions_per_process: AnyInt = 1,
        num_processes: AnyInt = 4,
        tabu_list_size: AnyInt = 20,
        neighborhood_size: AnyInt = 300,
        neighborhood_wait: DeprecatedFloat | None = None,
        probability_change_machine: AnyFloat = 0.8,
        reset_threshold: AnyInt = 100,
        initial_solutions: list[Solution] | None = None,
        benchmark: bool = False,
        verbose: bool = False,
        seed: Seed = None,
    ) -> Solution:
        """
        Performs parallel tabu search for a certain number of iterations.

        First the function generates random initial solutions if the initial_solutions parameter is None,
        then it forks a number of child processes to run tabu search.

        The parent process waits for the child processes to finish, then collects their results and updates self.solution.

        :type iterations: int
        :param iterations: number of iterations for each tabu search to go through

        :type num_solutions_per_process: int
        :param num_solutions_per_process: number of best solutions that one tabu search process should gather. They
            are different schedules, and fewer if a search has not seen that many, see TabuSearchAgent.

        :type num_processes: int
        :param num_processes: number of processes to run tabu search in parallel

        :type tabu_list_size: int
        :param tabu_list_size: tabu tenure: number of iterations for which an operation may not be put back on a
            machine that it left, see TabuSearchAgent

        :type neighborhood_size: int
        :param neighborhood_size: most evaluations of a move in an iteration, see TabuSearchAgent

        :type neighborhood_wait: float
        :param neighborhood_wait: deprecated and without effect, it was the time limit for generating a neighborhood

        :type probability_change_machine: float
        :param probability_change_machine: probability that another machine of an operation is looked at when the
            operation is moved, must be in range [0, 1]

        :type reset_threshold: int
        :param reset_threshold: number of iterations without a new best solution after which the tabu tenure grows,
            see TabuSearchAgent

        :type initial_solutions: [Solution]
        :param initial_solutions: initial solutions to start the tabu searches from

        :type benchmark: bool
        :param benchmark: if true benchmark data is gathered (e.g. # of iterations, makespans, etc.)

        :type verbose: bool
        :param verbose: if true runs in verbose mode

        :type seed: None | int | [int] | numpy.random.SeedSequence
        :param seed: seed of the random number generators. The same seed and the same parameters give the same result,
            see the seed attribute of Solver. None takes entropy from the operating system.

        :rtype: Solution
        :returns: best solution found

        :raise: TabuSearchWorkerException if one of the processes failed
        :raise: ValueError if a parameter of the search is out of range
        """
        tabu_search.ts._warn_neighborhood_wait(neighborhood_wait, stacklevel=2)
        return self._tabu_search(
            iterations,
            time_condition=False,
            num_solutions_per_process=num_solutions_per_process,
            num_processes=num_processes,
            tabu_list_size=tabu_list_size,
            neighborhood_size=neighborhood_size,
            probability_change_machine=probability_change_machine,
            reset_threshold=reset_threshold,
            initial_solutions=initial_solutions,
            benchmark=benchmark,
            verbose=verbose,
            progress_bar=False,
            seed=seed,
        )

    def _tabu_search(
        self,
        stopping_condition: AnyFloat,
        time_condition: bool,
        num_solutions_per_process: AnyInt,
        num_processes: AnyInt,
        tabu_list_size: AnyInt,
        neighborhood_size: AnyInt,
        probability_change_machine: AnyFloat,
        reset_threshold: AnyInt,
        initial_solutions: list[Solution] | None,
        benchmark: bool,
        verbose: bool,
        progress_bar: bool,
        seed: Seed,
    ) -> Solution:
        """
        Performs parallel tabu search until the stopping condition is met.

        First the function generates random initial solutions if the initial_solutions parameter is None,
        then it forks a number of child processes to run tabu search.

        The parent process waits for the child processes to finish, then collects their results and updates self.solution.

        :type stopping_condition: float
        :param stopping_condition: either the duration in seconds or the number of iterations to search

        :type time_condition: bool
        :param time_condition: if true tabu search is ran for stopping_condition number of seconds else tabu search is ran for stopping_condition number of generations

        :type num_solutions_per_process: int
        :param num_solutions_per_process: number of best solutions that one tabu search process should gather. They
            are different schedules, and fewer if a search has not seen that many, see TabuSearchAgent.

        :type num_processes: int
        :param num_processes: number of processes to run tabu search in parallel

        :type tabu_list_size: int
        :param tabu_list_size: tabu tenure: number of iterations for which an operation may not be put back on a
            machine that it left, see TabuSearchAgent

        :type neighborhood_size: int
        :param neighborhood_size: most evaluations of a move in an iteration, see TabuSearchAgent

        :type probability_change_machine: float
        :param probability_change_machine: probability that another machine of an operation is looked at when the
            operation is moved, must be in range [0, 1]

        :type reset_threshold: int
        :param reset_threshold: number of iterations without a new best solution after which the tabu tenure grows,
            see TabuSearchAgent

        :type initial_solutions: [Solution]
        :param initial_solutions: initial solutions to start the tabu searches from

        :type benchmark: bool
        :param benchmark: if true benchmark data is gathered (e.g. # of iterations, makespans, etc.)

        :type verbose: bool
        :param verbose: if true runs in verbose mode

        :type progress_bar: bool
        :param progress_bar: if true a progress bar is shown on stderr

        :type seed: None | int | [int] | numpy.random.SeedSequence
        :param seed: seed of the random number generators. The same seed and the same parameters give the same result,
            see the seed attribute of Solver. None takes entropy from the operating system.

        :rtype: Solution
        :returns: best solution found

        :raise: TabuSearchWorkerException if one of the processes failed
        :raise: ValueError if a parameter of the search is out of range
        """
        seed_sequence = get_seed_sequence(seed)
        self.seed = get_seed_to_repeat(seed_sequence)

        # Every process has a seed for its initial solution and one for its search. They depend only on the seed of
        # the search and the position of the process, not on how many processes there are or which finishes first.
        initial_solutions = [] if initial_solutions is None else initial_solutions[:]
        number_of_agents = cast(int, max(num_processes, len(initial_solutions)))
        initial_solution_seed, search_seed = seed_sequence.spawn(2)
        initial_solution_seeds = initial_solution_seed.spawn(number_of_agents)
        initial_solutions += [
            SolutionFactory(self.data, seed=initial_solution_seeds[index]).get_solution()
            for index in range(len(initial_solutions), number_of_agents)
        ]

        ts_agent_list = [
            tabu_search.TabuSearchAgent(
                stopping_condition,
                time_condition,
                initial_solution,
                num_solutions_to_find=num_solutions_per_process,
                tabu_list_size=tabu_list_size,
                neighborhood_size=neighborhood_size,
                probability_change_machine=probability_change_machine,
                reset_threshold=reset_threshold,
                benchmark=benchmark,
                seed=agent_seed,
            )
            for initial_solution, agent_seed in zip(initial_solutions, search_seed.spawn(number_of_agents), strict=True)
        ]

        if verbose:
            if benchmark:
                print('Running benchmark of TS')
            else:
                print('Running TS')
            print('Parameters:')
            print(f'stopping_condition = {stopping_condition} {"seconds" if time_condition else "iterations"}')
            print('time_condition =', time_condition)
            print('num_solutions_per_process =', num_solutions_per_process)
            print('num_processes =', num_processes)
            print('tabu_list_size =', tabu_list_size)
            print('neighborhood_size =', neighborhood_size)
            print('probability_change_machine =', probability_change_machine)
            print('reset_threshold =', reset_threshold)
            print('seed =', self.seed)
            print()
            print("Initial Solution's makespans:")
            print([round(x.makespan) for x in initial_solutions])
            print()

        # run tabu search in child processes
        with (
            start_workers(ts_agent_list, verbose) as workers,
            _progress_bar(stopping_condition if progress_bar and time_condition else None) as update,
        ):
            self.ts_agent_list = collect_results(workers, update, verbose)

        # every agent has finished its search
        self.solution = min([cast(Solution, ts_agent.best_solution) for ts_agent in self.ts_agent_list])
        return self.solution

    def genetic_algorithm_time(
        self,
        runtime: AnyFloat | datetime.timedelta,
        population: list[Solution] | None = None,
        population_size: AnyInt = 200,
        selection_method_enum: GASelectionEnum | SelectionFunction = GASelectionEnum.RANDOM,
        mutation_probability: AnyFloat = 0.8,
        selection_size: AnyInt = 10,
        benchmark: bool = False,
        verbose: bool = False,
        progress_bar: bool = False,
        seed: Seed = None,
    ) -> Solution:
        """
        Performs the genetic algorithm for a certain number of seconds.

        First this function generates a random initial population if the population parameter is None,
        then it runs GA with the parameters specified and updates self.solution.

        :type runtime: float | datetime.timedelta
        :param runtime: either the number of seconds or timedelta to run the GA for

        :type population: [Solution]
        :param population: list of Solutions to start the GA from

        :type population_size: int
        :param population_size: size of the initial population

        :type selection_method_enum: GASelectionEnum
        :param selection_method_enum: selection method to use for selecting parents from the population. Options are GASelectionEnum.TOURNAMENT, GASelectionEnum.FITNESS_PROPORTIONATE, GASelectionEnum.RANDOM (the default).
            Every solution is a parent once per generation, so the method decides who is paired with whom, not who survives.

        :type mutation_probability: float
        :param mutation_probability: probability of each of the two mutations of a child: putting a random operation on
            one of its machines, and moving a random operation to another place in the order of the schedule. Must be in
            range [0, 1]

        :type selection_size: int
        :param selection_size: size of the selection group for tournament style selection, the other selection methods
            of GASelectionEnum do not use it

        :type benchmark: bool
        :param benchmark: if true benchmark data is gathered (i.e. # of iterations, makespans, min makespan iteration)

        :type verbose: bool
        :param verbose: if true runs in verbose mode

        :type progress_bar: bool
        :param progress_bar: if true a progress bar is shown on stderr

        :type seed: None | int | [int] | numpy.random.SeedSequence
        :param seed: seed of the random number generator, None takes entropy from the operating system. A search that
            runs for a certain time gets as far as the machine lets it, so the same seed does not give the same result.

        :rtype: Solution
        :returns: best solution found
        """
        runtime_seconds: AnyFloat
        if isinstance(runtime, datetime.timedelta):
            runtime_seconds = runtime.total_seconds()
        else:
            runtime_seconds = runtime
        return self._genetic_algorithm(
            runtime_seconds,
            time_condition=True,
            population=population,
            population_size=population_size,
            selection_method_enum=selection_method_enum,
            mutation_probability=mutation_probability,
            selection_size=selection_size,
            benchmark=benchmark,
            verbose=verbose,
            progress_bar=progress_bar,
            seed=seed,
        )

    def genetic_algorithm_iter(
        self,
        iterations: AnyFloat,
        population: list[Solution] | None = None,
        population_size: AnyInt = 200,
        selection_method_enum: GASelectionEnum | SelectionFunction = GASelectionEnum.RANDOM,
        mutation_probability: AnyFloat = 0.8,
        selection_size: AnyInt = 10,
        benchmark: bool = False,
        verbose: bool = False,
        seed: Seed = None,
    ) -> Solution:
        """
        Performs the genetic algorithm for a certain number of generations.

        First this function generates a random initial population if the population parameter is None,
        then it runs GA with the parameters specified and updates self.solution.

        :type iterations: int
        :param iterations: number of generations to go through during the GA

        :type population: [Solution]
        :param population: list of Solutions to start the GA from

        :type population_size: int
        :param population_size: size of the initial population

        :type selection_method_enum: GASelectionEnum
        :param selection_method_enum: selection method to use for selecting parents from the population. Options are GASelectionEnum.TOURNAMENT, GASelectionEnum.FITNESS_PROPORTIONATE, GASelectionEnum.RANDOM (the default).
            Every solution is a parent once per generation, so the method decides who is paired with whom, not who survives.

        :type mutation_probability: float
        :param mutation_probability: probability of each of the two mutations of a child: putting a random operation on
            one of its machines, and moving a random operation to another place in the order of the schedule. Must be in
            range [0, 1]

        :type selection_size: int
        :param selection_size: size of the selection group for tournament style selection, the other selection methods
            of GASelectionEnum do not use it

        :type benchmark: bool
        :param benchmark: if true benchmark data is gathered (i.e. # of iterations, makespans, min makespan iteration)

        :type verbose: bool
        :param verbose: if true runs in verbose mode

        :type seed: None | int | [int] | numpy.random.SeedSequence
        :param seed: seed of the random number generator. The same seed and the same parameters give the same result,
            see the seed attribute of Solver. None takes entropy from the operating system.

        :rtype: Solution
        :returns: best solution found
        """
        return self._genetic_algorithm(
            iterations,
            time_condition=False,
            population=population,
            population_size=population_size,
            selection_method_enum=selection_method_enum,
            mutation_probability=mutation_probability,
            selection_size=selection_size,
            benchmark=benchmark,
            verbose=verbose,
            progress_bar=False,
            seed=seed,
        )

    def _genetic_algorithm(
        self,
        stopping_condition: AnyFloat,
        time_condition: bool,
        population: list[Solution] | None = None,
        population_size: AnyInt = 200,
        selection_method_enum: GASelectionEnum | SelectionFunction = GASelectionEnum.RANDOM,
        mutation_probability: AnyFloat = 0.8,
        selection_size: AnyInt = 5,
        benchmark: bool = False,
        verbose: bool = False,
        progress_bar: bool = False,
        seed: Seed = None,
    ) -> Solution:
        """
        Performs the genetic algorithm until the stopping condition is met.

        First this function generates a random initial population if the population parameter is None,
        then it runs GA with the parameters specified and updates self.solution.

        :type stopping_condition: float
        :param stopping_condition: either the duration in seconds or the number of generations to iterate through

        :type time_condition: bool
        :param time_condition: if true GA is ran for stopping_condition number of seconds else GA is ran for stopping_condition number of iterations

        :type population: [Solution]
        :param population: list of Solutions to start the GA from

        :type population_size: int
        :param population_size: size of the initial population

        :type selection_method_enum: GASelectionEnum
        :param selection_method_enum: selection method to use for selecting parents from the population. Options are GASelectionEnum.TOURNAMENT, GASelectionEnum.FITNESS_PROPORTIONATE, GASelectionEnum.RANDOM (the default).
            Every solution is a parent once per generation, so the method decides who is paired with whom, not who survives.

        :type mutation_probability: float
        :param mutation_probability: probability of each of the two mutations of a child: putting a random operation on
            one of its machines, and moving a random operation to another place in the order of the schedule. Must be in
            range [0, 1]

        :type selection_size: int
        :param selection_size: size of the selection group for tournament style selection, the other selection methods
            of GASelectionEnum do not use it

        :type benchmark: bool
        :param benchmark: if true benchmark data is gathered (i.e. # of iterations, makespans, min makespan iteration)

        :type verbose: bool
        :param verbose: if true runs in verbose mode

        :type progress_bar: bool
        :param progress_bar: if true a progress bar is shown on stderr

        :type seed: None | int | [int] | numpy.random.SeedSequence
        :param seed: seed of the random number generator. The same seed and the same parameters give the same result,
            see the seed attribute of Solver. None takes entropy from the operating system.

        :rtype: Solution
        :returns: best solution found
        """
        seed_sequence = get_seed_sequence(seed)
        self.seed = get_seed_to_repeat(seed_sequence)
        population_seed, search_seed = seed_sequence.spawn(2)

        population_factory = SolutionFactory(self.data, seed=population_seed)
        population = [] if population is None else population[:]
        population += [population_factory.get_solution() for _ in range(max(0, population_size - len(population)))]

        self.ga_agent = genetic_algorithm.GeneticAlgorithmAgent(
            stopping_condition,
            population,
            time_condition,
            selection_method_enum,
            mutation_probability,
            selection_size,
            benchmark,
            search_seed,
        )

        if verbose:
            if benchmark:
                print('Running benchmark of GA')
            else:
                print('Running GA')
            print('Parameters:')
            print(f'stopping_condition = {stopping_condition} {"seconds" if time_condition else "iterations"}')
            print('time_condition =', time_condition)
            print('population_size =', population_size)
            # not every callable has a __name__, e.g. functools.partial objects do not
            print('selection_method =', getattr(selection_method_enum, '__name__', selection_method_enum))
            print('mutation_probability =', mutation_probability)
            if selection_method_enum is GASelectionEnum.TOURNAMENT:
                print('selection_size =', selection_size)
            print('seed =', self.seed)

        with _progress_bar(stopping_condition if progress_bar and time_condition else None) as update:
            self.solution = self.ga_agent.start(callback=update)
        return self.solution

    def output_benchmark_results(
        self,
        output_dir: StrPath,
        title: str | None = None,
        auto_open: bool = True,
        include_plotlyjs: IncludePlotlyjs = True,
    ) -> None:
        """
        Outputs html files containing benchmark results in the output directory specified.

        The plots are drawn by plotly.js, which is about 4.7 MB. There is one html file per plot, up to six in all, and
        include_plotlyjs decides where they get it from:

        - True: it is in every one of these html files, which work without an internet connection.
        - 'cdn': they load it from the internet every time they are opened.
        - 'directory': they load it from the file plotly.min.js in output_dir, so the folder has one copy and works
          without an internet connection. A plotly.min.js that is already there is kept, so delete it after an update of
          plotly.

        :type output_dir: Path | str
        :param output_dir: path to the output directory to place the results into

        :type title: str
        :param title: title of the benchmark run

        :type auto_open: bool
        :param auto_open: if true index.html is automatically opened in a browser

        :type include_plotlyjs: bool | str
        :param include_plotlyjs: True, 'cdn' or 'directory', see above

        :returns: None

        :raise: NoBenchmarkResultsException if there is nothing to show, because neither tabu search nor the genetic
            algorithm ran with benchmark=True. If only one of them did, the report is about that one.
        :raise: ValueError if include_plotlyjs has another value
        """
        benchmark_plotter.output_benchmark_results(
            output_dir,
            ts_agent_list=self.ts_agent_list,
            ga_agent=self.ga_agent,
            title=title,
            auto_open=auto_open,
            include_plotlyjs=include_plotlyjs,
        )

    def iplot_benchmark_results(self) -> None:
        """
        Plots the benchmark results in an ipython notebook.

        :returns: None

        :raise: NoBenchmarkResultsException if there is nothing to show, because neither tabu search nor the genetic
            algorithm ran with benchmark=True. If only one of them did, the plots are about that one.
        """
        benchmark_plotter.iplot_benchmark_results(ts_agent_list=self.ts_agent_list, ga_agent=self.ga_agent)
