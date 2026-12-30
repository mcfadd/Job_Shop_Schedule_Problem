import statistics
from collections.abc import Callable
from enum import Enum, member
from typing import Any, TypeAlias, cast

from .._rng import Rng
from .._types import AnyFloat, AnyInt, IntcArray, Seed
from ..exception import InfeasibleSolutionException
from ..solution import Solution, SolutionFactory
from ..util import check_stopping_condition, get_stop_condition
from ._ga_helpers import children_resemble_own_parents, crossover

"""
GA selection functions
"""

# for the selection functions when they are called without a generator, seeded by the operating system
_default_rng = Rng()


def _tournament_selection(population: list[Solution], selection_size: AnyInt, rng: Rng | None = None) -> Solution:
    """
    Tournament style selection for the genetic algorithm.

    This function selects selection_size solutions from the population,
    then removes the best solution out of the selection from the population and returns it.
    If the population has fewer solutions than that, all of them are the selection.

    See https://en.wikipedia.org/wiki/Tournament_selection for more info.

    :param population: population of solutions
    :param selection_size: size of the selection group
    :param rng: random number generator of the search, None uses one that belongs to this module

    :returns: a Solution from the population
    """
    selection_indices = (_default_rng if rng is None else rng).sample(
        len(population), min(selection_size, len(population))
    )
    # of several best solutions the one that was drawn first
    return population.pop(min(selection_indices, key=lambda index: population[index].makespan))


def _fitness_proportionate_selection(
    population: list[Solution], selection_size: AnyInt | None = None, rng: Rng | None = None
) -> Solution:
    """
    Fitness proportionate selection for the genetic algorithm (also called roulette wheel selection).

    This function randomly removes a solution from the population and returns it. A solution with a shorter makespan
    is more likely to be selected: its probability is proportional to its fitness, which is the largest makespan in
    the population plus the smallest one minus its own. The best solution is then as many times more likely than the
    worst as its makespan is shorter, and all are equally likely if their makespans are equal.

    See https://en.wikipedia.org/wiki/Fitness_proportionate_selection for more info.

    :param population: population of solutions
    :param selection_size: not used
    :param rng: random number generator of the search, None uses one that belongs to this module

    :returns: a Solution from the population
    """
    makespans = [sol.makespan for sol in population]
    # The makespan is to be minimized, so it is not the fitness itself: that preferred the worst solutions.
    largest_plus_smallest = max(makespans) + min(makespans)
    fitness_sum = sum(largest_plus_smallest - makespan for makespan in makespans)
    s = fitness_sum * (_default_rng if rng is None else rng).random()
    partial_sum: float = 0
    for sol in population:
        partial_sum += largest_plus_smallest - sol.makespan
        if partial_sum >= s:
            # list.remove takes the first solution that is equal out of the list, which is another object if the
            # population has the same solution twice. It compares with every solution before this one.
            population.remove(sol)
            return sol
    # From Python 3.12 on sum() is more exact than adding up, so s can be a rounding error above the last partial_sum.
    return population.pop()


def _random_selection(
    population: list[Solution], selection_size: AnyInt | None = None, rng: Rng | None = None
) -> Solution:
    """
    Random selection for the genetic algorithm.

    This function randomly removes a solution from the population and returns it.

    :param population: population of solutions
    :param selection_size: not used
    :param rng: random number generator of the search, None uses one that belongs to this module

    :returns: a solution from the population
    """
    return population.pop((_default_rng if rng is None else rng).below(len(population)))


class GASelectionEnum(Enum):
    """
    Enumeration of the methods for selecting parent solutions for the genetic algorithm.

    A member can be called like a function: ``GASelectionEnum.TOURNAMENT(population, selection_size)`` removes a
    solution from the list ``population`` and returns it. The genetic algorithm also accepts any other callable that
    does this in place of a member.

    The genetic algorithm selects until fewer than two solutions are left, so every solution is selected once per
    generation. The method decides which solutions are parents together, not which of them survive: that is decided
    between a child and its parent, see GeneticAlgorithmAgent. RANDOM is the default. It found shorter schedules than
    TOURNAMENT in searches of 300 to 1000 generations and equally good ones in longer searches, and equally good ones
    as FITNESS_PROPORTIONATE, which takes about twice as long per generation with a population of 200.

    The genetic algorithm calls a member with a third argument, the random number generator of the search, so that a
    search with a seed can be repeated. Another callable gets the two arguments above. If it makes random choices it
    has to bring its own generator, and the search can be repeated only if that one starts from the same state. That
    includes a function that calls a member, e.g. with another selection_size: without the third argument the member
    draws from a generator that no seed has an influence on.
    """

    # member() is needed because a plain function in an Enum body becomes a method instead of a member.

    #: Tournament style selection. Randomly picks ``selection_size`` solutions and selects the best of them.
    #: See https://en.wikipedia.org/wiki/Tournament_selection for more info.
    TOURNAMENT = member(_tournament_selection)

    #: Fitness proportionate selection (also called roulette wheel selection). A solution with a shorter makespan is
    #: more likely to be selected: the probability is proportional to the largest makespan in the population plus the
    #: smallest one minus its own.
    #: See https://en.wikipedia.org/wiki/Fitness_proportionate_selection for more info.
    FITNESS_PROPORTIONATE = member(_fitness_proportionate_selection)

    #: Random selection. Every solution is equally likely to be selected.
    RANDOM = member(_random_selection)

    def __call__(self, *args: Any, **kwargs: Any) -> Solution:
        solution: Solution = self.value(*args, **kwargs)
        return solution

    @property
    def __name__(self) -> str:
        # Functions have a __name__, so a member and a user's own selection function can be reported the same way.
        return self.name


# The second parameter gets selection_size as it was passed in, which may be a numpy integer. It is an int here all the
# same: with AnyInt, a function with the parameter `selection_size: int` would be a type error.
SelectionFunction: TypeAlias = Callable[[list[Solution], int], Solution]
'A selection method of your own, see GASelectionEnum. It is called with the population and selection_size.'

"""
GA agent class
"""

# Number of crossovers of the same two parents after which the search for a child ends. In 56,400 children that were
# bred on five instances the most that one of them took was 19.
_MAX_BREEDING_ATTEMPTS = 100


class GeneticAlgorithmAgent:
    """
    Genetic algorithm optimization agent.

    A generation goes like this:

    1. The selection method takes two parents out of the population, again and again until fewer than two solutions
       are left. So every solution is a parent once per generation, and the selection method decides who is paired
       with whom, not who survives. With tournament selection the better solutions are paired with each other.
    2. Two parents have two children. A child gets a block of operations from one parent and the other operations in
       the order of the other parent (crossover). Then, each with mutation_probability, one of its operations is put
       on one of the machines that can run it, and one is moved to another place in the order of the schedule.
    3. Each child competes with the parent that it is more similar to, and takes its place in the next generation if
       it is at least as good. This is deterministic crowding (S. W. Mahfoud, "Crowding and preselection revisited",
       Parallel Problem Solving from Nature 2, 1992). It keeps different solutions in the population, and the best
       solution of a generation is never worse than that of the one before.

    A solution that is in the next generation already is not added to it again: the one that lost the competition
    goes on in its place, or a random solution if that one is there as well.

    The population stays diverse, so the search keeps finding better solutions for thousands of generations, but it
    starts slowly: give it 1000 generations or more. After 100 generations its best solution is usually worse than
    with the rule that this one replaced, which let the best two of parents and children go on.

    :param stopping_condition: either the duration to run GA in seconds or the number of generations to iterate through,
        of which a fraction is rounded up
    :param population: list of Solutions to start the GA from, must not be empty
    :param time_condition: if true GA runs for stopping_condition seconds, else for stopping_condition generations
    :param selection_method_enum: selection method to use for selecting parents from the population, which decides
        who is paired with whom. It is a member of GASelectionEnum, by default RANDOM, or a function of your own, see
        there.
    :param mutation_probability: probability of each of the two mutations of a child, in range [0, 1]: putting a random
        operation on one of its machines, and moving a random operation to another place in the order of the schedule
    :param selection_size: size of the selection group for tournament style selection, the other members of
        GASelectionEnum do not use it. A callable that is not a member is called with it, and always with at
        least as many solutions. So some solutions are left over, which are not parents in that generation.
    :param benchmark: if true benchmark data is gathered
    :param seed: seed of the random number generator, None takes entropy from the operating system for every start.
        With the same seed, a search that is bounded by iterations finds the same solutions again.

    :raise: ValueError if stopping_condition is negative, selection_size is less than 2, mutation_probability is not in
        [0, 1] or the population is empty
    """

    def __init__(
        self,
        stopping_condition: AnyFloat,
        population: list[Solution],
        time_condition: bool = False,
        selection_method_enum: GASelectionEnum | SelectionFunction = GASelectionEnum.RANDOM,
        mutation_probability: AnyFloat = 0.8,
        selection_size: AnyInt = 2,
        benchmark: bool = False,
        seed: Seed = None,
    ) -> None:
        """
        Initializes an instance of GeneticAlgorithmAgent.

        See help(GeneticAlgorithmAgent)
        """
        if selection_size is None or selection_size <= 1:
            raise ValueError(f'selection_size is {selection_size}, expected an integer greater than 1')
        if not 0 <= mutation_probability <= 1:
            raise ValueError(f'mutation_probability must be in range [0, 1], not {mutation_probability}')
        if len(population) == 0:
            raise ValueError('population must have at least one solution')
        check_stopping_condition(stopping_condition, time_condition)

        # parameters
        self.runtime: AnyFloat | None = None
        'seconds to search, None if the search is bounded by iterations'

        self.iterations: AnyFloat | None = None
        'generations to iterate through, None if the search is bounded by time'
        self.time_condition = time_condition
        if time_condition:
            self.runtime = stopping_condition
        else:
            self.iterations = stopping_condition

        self.initial_population = population
        self.population_size = len(population)
        self.selection_method = selection_method_enum
        self.mutation_probability = mutation_probability
        self.selection_size = selection_size
        self.benchmark = benchmark
        self.seed = seed

        # results
        self.result_population: list[Solution] = []
        'population after the last generation, empty before start()'

        self.best_solution: Solution | None = None
        'best solution found, None before start()'

        if benchmark:
            self.benchmark_iterations: int = 0
            'number of generations made, only with benchmark=True'

            self.best_solution_makespan_v_iter: list[float] = []
            'makespan of the best solution so far after every generation, only with benchmark=True'

            self.avg_population_makespan_v_iter: list[float] = []
            'mean makespan of the population before every generation, only with benchmark=True'

            # an empty list before start()
            self.min_makespan_coordinates: tuple[int, float] = cast(Any, [])
            'generation that found the best solution, or 0 for an initial one, and its makespan, only with benchmark=True'

    def _breed(
        self,
        parent1: Solution,
        parent2: Solution,
        dependency_matrix_index_encoding: IntcArray,
        out_of_time: Callable[[], bool],
        rng: Rng | None = None,
    ) -> tuple[Solution, bool]:
        """
        Breeds a child that is feasible and differs from both parents.

        Some parents have no such child, e.g. the two solutions of an instance that has no others. So the search for one
        ends after _MAX_BREEDING_ATTEMPTS crossovers, or when the time is up, and parent1 takes the place of the child.

        :param parent1: parent to pick a block of operations from
        :param parent2: parent to fill the remaining operations from
        :param dependency_matrix_index_encoding: dependency matrix index encoding from static Data
        :param out_of_time: function without parameters that returns True if the time of the search is up
        :param rng: random number generator of the search

        :returns: the child or parent1, and True if the time ran out before there was a child
        """
        for _ in range(_MAX_BREEDING_ATTEMPTS):
            # the try except block is because sometimes the crossover operation results in a setup of -1
            # which then produces an infeasible solution. This is due to the sequence dependency setup times matrix not allowing for wait time.
            try:
                child = crossover(
                    parent1,
                    parent2,
                    self.mutation_probability,
                    dependency_matrix_index_encoding,
                    rng,
                )
                if child != parent1 and child != parent2:
                    return child, False
            except InfeasibleSolutionException:
                pass

            if out_of_time():
                return parent1, True

        return parent1, False

    def start(self, callback: Callable[[], object] | None = None) -> Solution:
        """
        Starts the genetic algorithm for this GeneticAlgorithmAgent.

        :param callback: function without parameters that is called for every pair of parents, e.g. to show progress

        :returns: best Solution found
        """
        population = self.initial_population[:]
        best_solution = min(population)
        iterations = 0

        # get static data
        data = self.initial_population[0].data
        dependency_matrix_index_encoding = data.job_task_index_matrix

        # one generator for everything that is random in this search
        rng = Rng(self.seed)
        factory = SolutionFactory(data, seed=rng)
        if isinstance(self.selection_method, GASelectionEnum):
            selection_function: Callable[[list[Solution], AnyInt, Rng], Solution] = self.selection_method.value
            # every solution gets a partner, one is left over if their number is odd
            smallest_population_to_select_from = 2

            def select(population: list[Solution]) -> Solution:
                return selection_function(population, self.selection_size, rng)
        else:
            # A callable of the user has always been called with at least selection_size solutions, and may count on
            # that. The solutions that are left over go to the next generation as they are.
            smallest_population_to_select_from = self.selection_size + 1

            def select(population: list[Solution]) -> Solution:
                # selection_size may be a numpy integer, see SelectionFunction
                return self.selection_method(population, self.selection_size)  # type: ignore[arg-type]

        # variables used for benchmarks
        best_solution_makespan_v_iter: list[float] = []
        avg_population_makespan_v_iter: list[float] = []
        best_solution_iteration = 0

        # create stopping condition function
        stop_condition = get_stop_condition(self.time_condition, self.runtime, self.iterations)

        # an iteration-bound search is never out of time within a generation
        def out_of_time_condition() -> bool:
            return stop_condition(iterations)

        not_done = True
        while not stop_condition(iterations):
            if self.benchmark:
                avg_population_makespan_v_iter.append(statistics.mean([sol.makespan for sol in population]))

            next_population: list[Solution] = []
            # the solutions that the loop has added to next_population, to look them up without comparing with each
            in_next_population: set[Solution] = set()
            while len(population) >= smallest_population_to_select_from and not_done:
                if callback is not None:
                    callback()

                parent1 = select(population)
                parent2 = select(population)

                # breed the parents to produce child1 (parent1 cross parent2) and child2 (parent2 cross parent1)
                # Note mutation happens in crossover function
                child1, out_of_time = self._breed(
                    parent1,
                    parent2,
                    dependency_matrix_index_encoding,
                    out_of_time_condition,
                    rng,
                )
                if out_of_time:
                    not_done = False

                child2, out_of_time = self._breed(
                    parent2,
                    parent1,
                    dependency_matrix_index_encoding,
                    out_of_time_condition,
                    rng,
                )
                if out_of_time:
                    not_done = False

                # Deterministic crowding: each child competes with the parent that it is more similar to, and takes
                # its place in the next generation if it is at least as good. If the best two of the four went on
                # instead, they would often be the better parent and the child that resembles it, the other parent
                # would be lost, and the whole population would become copies of one solution with small differences
                # within a few hundred generations.
                if not_done:
                    if children_resemble_own_parents(
                        parent1, parent2, child1, child2, dependency_matrix_index_encoding
                    ):
                        competitions = ((child1, parent1), (child2, parent2))
                    else:
                        competitions = ((child1, parent2), (child2, parent1))

                    for child, parent in competitions:
                        # A child that is as good as its parent wins, so that the search can move on among equally
                        # good solutions.
                        winner, loser = (parent, child) if parent < child else (child, parent)
                        # a solution that is in the next generation already is not added again
                        if winner in in_next_population:
                            # if both are in next_population already, add a random solution
                            winner = factory.get_solution() if loser in in_next_population else loser
                        next_population.append(winner)
                        in_next_population.add(winner)
                else:
                    next_population.append(parent1)
                    next_population.append(parent2)

                # check for better solution than best_solution
                if min(child1, child2) < best_solution:
                    best_solution = min(child1, child2)
                    if self.benchmark:
                        best_solution_iteration = iterations

            if self.benchmark:
                best_solution_makespan_v_iter.append(best_solution.makespan)
                iterations += 1
            elif not self.time_condition:
                iterations += 1

            next_population += population
            population = next_population

        self.best_solution = best_solution
        self.result_population = population

        if self.benchmark:
            self.benchmark_iterations = iterations
            self.best_solution_makespan_v_iter = best_solution_makespan_v_iter
            self.avg_population_makespan_v_iter = avg_population_makespan_v_iter
            self.min_makespan_coordinates = (best_solution_iteration, best_solution.makespan)

        return self.best_solution
