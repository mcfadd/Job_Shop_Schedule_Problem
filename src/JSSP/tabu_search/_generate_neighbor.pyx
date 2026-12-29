from ..solution import Solution
cimport cython
import numpy as np

from .._rng cimport Rng, bitgen_t, random_below, random_double
from .._rng import Rng as _Rng

# for callers that do not hand over a generator, seeded by the operating system
cdef Rng _default_rng = _Rng()


@cython.boundscheck(False)
@cython.wraparound(False)
@cython.nonecheck(False)
cpdef generate_neighbor(solution, double probability_change_machine, int[:, ::1] dependency_matrix_index_encoding, int[:, ::1] usable_machines_matrix, Rng rng=None):
    """
    Generates a Solution instance that is a neighbor of the solution parameter.

    :type solution: Solution
    :param solution: solution to generate a neighbor of
    
    :type probability_change_machine: float
    :param probability_change_machine: probability of changing a chosen operation's machine in the neighbor
    
    :type dependency_matrix_index_encoding: nparray
    :param dependency_matrix_index_encoding: dependency matrix index encoding from static Data
    
    :type usable_machines_matrix: nparray
    :param usable_machines_matrix: usable machines matrix from static Data

    :type rng: Rng
    :param rng: random number generator of the search, None uses one that belongs to this module

    :rtype: Solution
    :returns: neighbor of the solution parameter
    """
    cdef int[:, ::1] result_operation_2d_array = np.copy(solution.operation_2d_array)
    cdef int[::1] operation, usable_machines
    cdef Py_ssize_t random_index, lower_index, upper_index, placement_index, min_machine_makespan, i
    cdef int job_id, sequence
    cdef double[::1] makespans
    cdef bitgen_t *bitgen = _default_rng.bitgen if rng is None else rng.bitgen
    lower_index = 0
    upper_index = 0

    # this is to ensure we are not inserting the randomly removed operation into the same place
    while lower_index >= upper_index:

        random_index = random_below(bitgen, result_operation_2d_array.shape[0])
        operation = result_operation_2d_array[random_index]
        job_id = operation[0]
        sequence = operation[2]

        # find a lower bound for possible placement of the operation
        lower_index = random_index - 1
        while lower_index >= 0 and not (
                result_operation_2d_array[lower_index, 0] == job_id and result_operation_2d_array[lower_index, 2] == sequence - 1):
            lower_index -= 1

        lower_index = 0 if lower_index < 0 else lower_index + 1

        # find an upper bound for possible placement of the operation
        upper_index = random_index + 1
        while upper_index < result_operation_2d_array.shape[0] and not (
                result_operation_2d_array[upper_index, 0] == job_id and result_operation_2d_array[upper_index, 2] == sequence + 1):
            upper_index += 1

        if upper_index >= result_operation_2d_array.shape[0] - 1:
            upper_index = upper_index - 2
        else:
            upper_index = upper_index - 1

    result_operation_2d_array = np.delete(result_operation_2d_array, random_index, axis=0)

    # get a random placement index that is in between lower and upper index (bounds) and not equal to the random index
    placement_index = random_index
    while placement_index == random_index:
        placement_index = lower_index + <Py_ssize_t> random_below(bitgen, upper_index + 1 - lower_index)

    # randomly change operation's machine if probability condition is met
    if random_double(bitgen) < probability_change_machine:
        i = dependency_matrix_index_encoding[operation[0], operation[1]]
        # a row has the usable machines of the task over and over, up to the number of machines
        operation[3] = usable_machines_matrix[i, random_below(bitgen, usable_machines_matrix.shape[1])]

    return Solution(solution.data, np.insert(result_operation_2d_array, placement_index, operation, axis=0))
