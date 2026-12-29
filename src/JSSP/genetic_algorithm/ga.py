import random
import statistics
from enum import Enum, member

from ..exception import InfeasibleSolutionException
from ..solution import SolutionFactory
from ..util import get_stop_condition
from ._ga_helpers import crossover

"""
GA selection functions
"""


def _tournament_selection(*args):
    """
    Tournament style selection for the genetic algorithm.

    This function selects args[1] (i.e. selection_size) solutions from the population,
    then removes the best solution out of the selection from the population and returns it.

    See https://en.wikipedia.org/wiki/Tournament_selection for more info.

    :param args: list where args[0] is the population of solutions and args[1] is the selection size

    :rtype: Solution
    :returns: a Solution from the population
    """
    selection_indices = random.sample(range(len(args[0])), args[1])
    selection_group = sorted([index for index in selection_indices], key=lambda index: args[0][index].makespan)

    parent = args[0].pop(selection_group[0])
    return parent


def _fitness_proportionate_selection(*args):
    """
    Fitness proportionate selection for the genetic algorithm (also called roulette wheel selection).

    This function first normalizes the fitness values (makespan) of the solutions in the population,
    then randomly removes a solution from the population and returns it.

    See https://en.wikipedia.org/wiki/Fitness_proportionate_selection for more info.

    :param args: list where args[0] is the population

    :rtype: Solution
    :returns: a Solution from the population
    """
    fitness_sum = sum(sol.makespan for sol in args[0])
    s = random.uniform(0, fitness_sum)
    partial_sum = 0
    for sol in args[0]:
        partial_sum += sol.makespan
        if partial_sum >= s:
            args[0].remove(sol)
            return sol


def _random_selection(*args):
    """
    Random selection for the genetic algorithm.

    This function randomly removes a solution from the population and returns it.

    :param args: list where args[0] is the population

    :rtype: Solution
    :returns: a solution from the population
    """
    return args[0].pop(random.randrange(0, len(args[0])))


class GASelectionEnum(Enum):
    """
    Enumeration of the methods for selecting parent solutions for the genetic algorithm.

    A member can be called like a function: ``GASelectionEnum.TOURNAMENT(population, selection_size)`` removes a
    solution from the list ``population`` and returns it. The genetic algorithm also accepts any other callable that
    does this in place of a member.
    """

    # member() is needed because a plain function in an Enum body becomes a method instead of a member.

    #: Tournament style selection. Randomly picks ``selection_size`` solutions and selects the best of them.
    #: See https://en.wikipedia.org/wiki/Tournament_selection for more info.
    TOURNAMENT = member(_tournament_selection)

    #: Fitness proportionate selection (also called roulette wheel selection). The probability of selecting a solution
    #: is proportional to its makespan.
    #: See https://en.wikipedia.org/wiki/Fitness_proportionate_selection for more info.
    FITNESS_PROPORTIONATE = member(_fitness_proportionate_selection)

    #: Random selection. Every solution is equally likely to be selected.
    RANDOM = member(_random_selection)

    def __call__(self, *args):
        return self.value(*args)

    @property
    def __name__(self):
        # Functions have a __name__, so a member and a user's own selection function can be reported the same way.
        return self.name


"""
GA agent class
"""

# Number of crossovers of the same two parents after which the search for a child ends. In 56,400 children that were
# bred on five instances the most that one of them took was 19.
_MAX_BREEDING_ATTEMPTS = 100


class GeneticAlgorithmAgent:
    """
    Genetic algorithm optimization agent.

    :type stopping_condition: float
    :param stopping_condition: either the duration to run GA in seconds or the number of generations to iterate though

    :type population: [Solution]
    :param population: list of Solutions to start the GA from, must not be empty

    :type time_condition: bool
    :param time_condition: if true GA is ran for stopping_condition number of seconds else it is ran for stopping_condition generations

    :type selection_method_enum: GASelectionEnum
    :param selection_method_enum: selection method to use for selecting parents from the population. (see GASelectionEnum for selection methods)

    :type mutation_probability: float
    :param mutation_probability: probability of mutating a child solution (i.e change a random operation's machine) in range [0, 1]

    :type selection_size: int
    :param selection_size: size of the selection group. (applicable only for tournament style selection)

    :type benchmark: bool
    :param benchmark: if true benchmark data is gathered
    """

    def __init__(
        self,
        stopping_condition,
        population,
        time_condition=False,
        selection_method_enum=GASelectionEnum.TOURNAMENT,
        mutation_probability=0.8,
        selection_size=2,
        benchmark=False,
    ):
        """
        Initializes an instance of GeneticAlgorithmAgent.

        See help(GeneticAlgorithmAgent)
        """
        assert selection_size is not None and 1 < selection_size, 'selection_size must be an integer greater than 1'

        # parameters
        self.runtime = None
        self.iterations = None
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

        # results
        self.result_population = []
        self.best_solution = None

        if benchmark:
            self.benchmark_iterations = 0
            self.best_solution_makespan_v_iter = []
            self.avg_population_makespan_v_iter = []
            self.min_makespan_coordinates = []

    def _breed(self, parent1, parent2, dependency_matrix_index_encoding, usable_machines_matrix, out_of_time):
        """
        Breeds a child that is feasible and differs from both parents.

        Some parents have no such child, e.g. the two solutions of an instance that has no others. So the search for one
        ends after _MAX_BREEDING_ATTEMPTS crossovers, or when the time is up, and parent1 takes the place of the child.

        :type parent1: Solution
        :param parent1: parent to pick a block of operations from

        :type parent2: Solution
        :param parent2: parent to fill the remaining operations from

        :type dependency_matrix_index_encoding: nparray
        :param dependency_matrix_index_encoding: dependency matrix index encoding from static Data

        :type usable_machines_matrix: nparray
        :param usable_machines_matrix: usable machines matrix from static Data

        :type out_of_time: function
        :param out_of_time: function without parameters that returns True if the time of the search is up

        :rtype: (Solution, bool)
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
                    usable_machines_matrix,
                )
                if child != parent1 and child != parent2:
                    return child, False
            except InfeasibleSolutionException:
                pass

            if out_of_time():
                return parent1, True

        return parent1, False

    def start(self, callback=None):
        """
        Starts the genetic algorithm for this GeneticAlgorithmAgent.

        :type callback: function
        :param callback: function without parameters that is called for every pair of parents, e.g. to show progress

        :rtype: Solution
        :returns: best Solution found
        """
        population = self.initial_population[:]
        best_solution = min(population)
        iterations = 0

        # get static data
        data = self.initial_population[0].data
        dependency_matrix_index_encoding = data.job_task_index_matrix
        usable_machines_matrix = data.usable_machines_matrix

        factory = SolutionFactory(data)

        # variables used for benchmarks
        best_solution_makespan_v_iter = []
        avg_population_makespan_v_iter = []
        best_solution_iteration = 0

        # create stopping condition function
        stop_condition = get_stop_condition(self.time_condition, self.runtime, self.iterations)

        # an iteration-bound search is never out of time within a generation
        def out_of_time_condition():
            return stop_condition(iterations)

        not_done = True
        while not stop_condition(iterations):
            if self.benchmark:
                avg_population_makespan_v_iter.append(statistics.mean([sol.makespan for sol in population]))

            next_population = []
            while len(population) > self.selection_size and not_done:
                if callback is not None:
                    callback()

                parent1 = self.selection_method(population, self.selection_size)
                parent2 = self.selection_method(population, self.selection_size)

                # breed the parents to produce child1 (parent1 cross parent2) and child2 (parent2 cross parent1)
                # Note mutation happens in crossover function
                child1, out_of_time = self._breed(
                    parent1, parent2, dependency_matrix_index_encoding, usable_machines_matrix, out_of_time_condition
                )
                if out_of_time:
                    not_done = False

                child2, out_of_time = self._breed(
                    parent2, parent1, dependency_matrix_index_encoding, usable_machines_matrix, out_of_time_condition
                )
                if out_of_time:
                    not_done = False

                # add best 2 individuals to next generation if they are not already in the next generation (elitist strategy)
                if not_done:
                    sorted_individuals = sorted([parent1, parent2, child1, child2])
                    added = 0
                    index = 0
                    while added < 2 and index < len(sorted_individuals):
                        if sorted_individuals[index] not in next_population:
                            next_population.append(sorted_individuals[index])
                            added += 1
                        index += 1

                    # if parent1, parent2, child1, and child2 are all in next_population, add random solutions
                    while added < 2:
                        next_population.append(factory.get_solution())
                        added += 1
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
