from ..solution import Solution
cimport cython
import numpy as np
from cpython.mem cimport PyMem_Malloc, PyMem_Free
from libc.string cimport memset

from .._rng cimport Rng, bitgen_t, random_below, random_double
from .._rng import Rng as _Rng
from ..solution._makespan cimport compute_makespans

# for callers that do not hand over a generator, seeded by the operating system
cdef Rng _default_rng = _Rng()

# looked up once, crossover calls it for every child
cdef object _new_array = np.empty
cdef object _intc = np.intc

# sequence number that stands for "the job has no operation in the block"
cdef int NOT_IN_BLOCK = -1

cdef str _NOT_THE_SAME_INSTANCE = 'crossover needs two solutions of the same instance'


@cython.boundscheck(False)
@cython.wraparound(False)
@cython.nonecheck(False)
cpdef int _check_placement(const int[::1] operation, const int[:, ::1] parent_operation_block):
    """
    Checks if an operation is already in or belongs above/below a parent's selected block of operations.

    crossover does the same for all operations of a parent at once. This function is what it has to agree with.
    
    :type operation: 1d nparray
    :param operation: operation to check placement for
    
    :type parent_operation_block: 2d nparray
    :param parent_operation_block: block of operations from the parent solution
    
    :rtype: int
    :returns: negative int if operation belongs above, 0 if operation is in, or positive int if operation belongs below parent block of operations
    """
    cdef int result = -2
    cdef Py_ssize_t row_index
    for row_index in range(parent_operation_block.shape[0]):

        if operation[0] == parent_operation_block[row_index, 0]:
            if operation[1] == parent_operation_block[row_index, 1]:
                return 0
            if result == -2 and operation[2] <= parent_operation_block[row_index, 2]:
                result = -1
            elif result == -2:
                result = 1

    return result


@cython.boundscheck(False)
@cython.wraparound(False)
cdef inline Py_ssize_t _task_index(const int[:, ::1] dependency_matrix_index_encoding,
                                   int job_id, int task_id, Py_ssize_t num_tasks) except -1:
    """
    Looks up the index of a task. It is checked, because a solution of another instance can have as many operations,
    and its tasks would be read and written outside of the arrays.
    """
    cdef Py_ssize_t index = -1
    if 0 <= job_id < dependency_matrix_index_encoding.shape[0] \
            and 0 <= task_id < dependency_matrix_index_encoding.shape[1]:
        index = dependency_matrix_index_encoding[job_id, task_id]
    if index < 0 or index >= num_tasks:
        raise ValueError(_NOT_THE_SAME_INSTANCE)
    return index


@cython.boundscheck(False)
@cython.wraparound(False)
cdef Py_ssize_t _count_differences(const int[:, ::1] operations,
                                   const int[:, ::1] other_operations,
                                   const int[:, ::1] dependency_matrix_index_encoding,
                                   int * machine_of_task) noexcept:
    """
    Counts the tasks that two solutions have on different machines, plus the places in the list where they have
    different operations. machine_of_task is memory for one int per task.
    """
    cdef Py_ssize_t row, differences = 0
    for row in range(operations.shape[0]):
        machine_of_task[dependency_matrix_index_encoding[operations[row, 0], operations[row, 1]]] = operations[row, 3]
    for row in range(other_operations.shape[0]):
        if machine_of_task[dependency_matrix_index_encoding[other_operations[row, 0], other_operations[row, 1]]] \
                != other_operations[row, 3]:
            differences += 1
        if operations[row, 0] != other_operations[row, 0] or operations[row, 1] != other_operations[row, 1]:
            differences += 1
    return differences


@cython.boundscheck(False)
@cython.wraparound(False)
cpdef bint children_resemble_own_parents(parent1, parent2, child1, child2, const int[:, ::1] dependency_matrix_index_encoding) except -1:
    """
    Says which child of two parents competes with which parent in deterministic crowding (Mahfoud, 1992): the pairs
    are chosen so that the children are as similar to their parents as possible. See distance for what is counted.

    :type parent1: Solution
    :param parent1: first parent

    :type parent2: Solution
    :param parent2: second parent

    :type child1: Solution
    :param child1: first child

    :type child2: Solution
    :param child2: second child

    :type dependency_matrix_index_encoding: nparray
    :param dependency_matrix_index_encoding: dependency matrix index encoding from static Data

    :rtype: bool
    :returns: True if child1 competes with parent1 and child2 with parent2, False if it is the other way round
    """
    cdef const int[:, ::1] p1 = parent1.operation_2d_array
    cdef const int[:, ::1] p2 = parent2.operation_2d_array
    cdef const int[:, ::1] c1 = child1.operation_2d_array
    cdef const int[:, ::1] c2 = child2.operation_2d_array
    cdef Py_ssize_t num_operations = p1.shape[0]
    if p2.shape[0] != num_operations or c1.shape[0] != num_operations or c2.shape[0] != num_operations:
        raise ValueError('the solutions are not of the same instance')

    cdef int * machine_of_task = <int *> PyMem_Malloc(sizeof(int) * num_operations)
    if machine_of_task == NULL:
        raise MemoryError()

    cdef Py_ssize_t own = _count_differences(p1, c1, dependency_matrix_index_encoding, machine_of_task) \
        + _count_differences(p2, c2, dependency_matrix_index_encoding, machine_of_task)
    cdef Py_ssize_t other = _count_differences(p1, c2, dependency_matrix_index_encoding, machine_of_task) \
        + _count_differences(p2, c1, dependency_matrix_index_encoding, machine_of_task)
    PyMem_Free(machine_of_task)
    return own <= other


cpdef Py_ssize_t distance(solution, other_solution, const int[:, ::1] dependency_matrix_index_encoding) except -1:
    """
    Measures how different two solutions of an instance are: the number of tasks that they have on different machines
    plus the number of places in their lists of operations where they have different operations.

    :type solution: Solution
    :param solution: a solution

    :type other_solution: Solution
    :param other_solution: another solution of the same instance

    :type dependency_matrix_index_encoding: nparray
    :param dependency_matrix_index_encoding: dependency matrix index encoding from static Data

    :rtype: int
    :returns: 0 for equal solutions, up to twice the number of operations
    """
    cdef const int[:, ::1] operations = solution.operation_2d_array
    cdef const int[:, ::1] other_operations = other_solution.operation_2d_array
    if operations.shape[0] != other_operations.shape[0]:
        raise ValueError('the solutions are not of the same instance')

    cdef int * machine_of_task = <int *> PyMem_Malloc(sizeof(int) * operations.shape[0])
    if machine_of_task == NULL:
        raise MemoryError()
    cdef Py_ssize_t differences = _count_differences(
        operations, other_operations, dependency_matrix_index_encoding, machine_of_task
    )
    PyMem_Free(machine_of_task)
    return differences


@cython.boundscheck(False)
@cython.wraparound(False)
cpdef void _change_machine(int[:, ::1] operations,
                           const int[:, ::1] dependency_matrix_index_encoding,
                           const double[:, ::1] task_processing_times_matrix,
                           Rng rng) noexcept:
    """
    Mutation of the machines: puts a random operation on one of the machines that can run it, each with the same
    probability. That may be the machine it is on.

    :type operations: nparray
    :param operations: operations of a solution, which are changed in place

    :type dependency_matrix_index_encoding: nparray
    :param dependency_matrix_index_encoding: dependency matrix index encoding from static Data

    :type task_processing_times_matrix: nparray
    :param task_processing_times_matrix: task processing times matrix from static Data

    :type rng: Rng
    :param rng: random number generator to draw from

    :returns: None
    """
    cdef bitgen_t *bitgen = rng.bitgen
    cdef Py_ssize_t row = random_below(bitgen, operations.shape[0])
    cdef Py_ssize_t task = dependency_matrix_index_encoding[operations[row, 0], operations[row, 1]]
    cdef Py_ssize_t num_machines = task_processing_times_matrix.shape[1]
    cdef Py_ssize_t machine, usable_machines = 0, choice

    # A machine that cannot run the task has a processing time of -1. The machines are counted here because a row of
    # usable_machines_matrix repeats them up to the number of all machines, and has some of them more often than
    # others if their number does not divide it.
    for machine in range(num_machines):
        if task_processing_times_matrix[task, machine] >= 0:
            usable_machines += 1

    choice = random_below(bitgen, usable_machines)
    for machine in range(num_machines):
        if task_processing_times_matrix[task, machine] >= 0:
            if choice == 0:
                operations[row, 3] = <int> machine
                return
            choice -= 1


@cython.boundscheck(False)
@cython.wraparound(False)
cpdef void _move_operation(int[:, ::1] operations, Rng rng) noexcept:
    """
    Mutation of the order: moves a random operation to another place in the list, each with the same probability,
    between the last operation of its job with a lower sequence number and the first one with a higher sequence number.
    So the operations of every job stay in the order of their sequence numbers. An operation that has no other place
    stays where it is.

    :type operations: nparray
    :param operations: operations of a solution, which are changed in place

    :type rng: Rng
    :param rng: random number generator to draw from

    :returns: None
    """
    cdef bitgen_t *bitgen = rng.bitgen
    cdef Py_ssize_t num_operations = operations.shape[0]
    cdef Py_ssize_t row = random_below(bitgen, num_operations)
    cdef int job_id = operations[row, 0]
    cdef int task_id = operations[row, 1]
    cdef int sequence = operations[row, 2]
    cdef int machine = operations[row, 3]
    cdef Py_ssize_t lower = row - 1
    cdef Py_ssize_t upper = row + 1
    cdef Py_ssize_t new_row, i, k

    while lower >= 0 and not (operations[lower, 0] == job_id and operations[lower, 2] < sequence):
        lower -= 1
    while upper < num_operations and not (operations[upper, 0] == job_id and operations[upper, 2] > sequence):
        upper += 1

    # the operation can be at the indices lower + 1 to upper - 1, one of which is where it is
    if upper - lower - 1 < 2:
        return
    new_row = lower + 1 + <Py_ssize_t> random_below(bitgen, upper - lower - 2)
    if new_row >= row:
        new_row += 1

    if new_row > row:
        for i in range(row, new_row):
            for k in range(4):
                operations[i, k] = operations[i + 1, k]
    else:
        for i in range(row, new_row, -1):
            for k in range(4):
                operations[i, k] = operations[i - 1, k]
    operations[new_row, 0] = job_id
    operations[new_row, 1] = task_id
    operations[new_row, 2] = sequence
    operations[new_row, 3] = machine


@cython.boundscheck(False)
@cython.wraparound(False)
@cython.nonecheck(False)
cpdef crossover(parent1, parent2, double probability_mutate, const int[:, ::1] dependency_matrix_index_encoding, usable_machines_matrix=None, Rng rng=None):
    """
    Crossover operation for GA.
    
    Randomly chooses a contiguous block of operations from parent1, 
    fills the remaining operations from parent2 around the block to produce a child solution,
    then mutates the child solution if the mutation criteria is met.

    There are two mutations, each with probability_mutate and independent of the other. The first puts a random
    operation on one of the machines that can run it. The second moves a random operation to another place in the
    list, between the operations of its job that have to come before and after it (a shift mutation that keeps the
    order within a job, as in e.g. F. Pezzella, G. Morganti and G. Ciaschetti, "A genetic algorithm for the flexible
    job-shop scheduling problem", Computers & Operations Research 35, 2008).

    An operation of parent2 that is not in the block goes above it if its job has no operation in the block, or if its
    sequence number is not higher than that of the first operation of its job in the block. Otherwise it goes below.
    The operations above and below keep the order they have in parent2.
    
    See https://en.wikipedia.org/wiki/Crossover_(genetic_algorithm) for more info on crossover
    See https://en.wikipedia.org/wiki/Mutation_(genetic_algorithm) for more info on mutation
    
    :type parent1: Solution
    :param parent1: parent to pick a block of operations from
    
    :type parent2: Solution
    :param parent2: parent to iterate over
    
    :type probability_mutate: float
    :param probability_mutate: probability of each of the two mutations
    
    :type dependency_matrix_index_encoding: nparray
    :param dependency_matrix_index_encoding: dependency matrix index encoding from static Data
    
    :type usable_machines_matrix: nparray
    :param usable_machines_matrix: not used any more: the machines of a task are those with a processing time in
        task_processing_times_matrix of the data of parent1

    :type rng: Rng
    :param rng: random number generator of the search, None uses one that belongs to this module

    :rtype: Solution
    :returns: child Solution
    :raise: InfeasibleSolutionException if the child is infeasible
    :raise: ValueError if the parents have fewer than two operations, or operations that are not of the same instance
    """
    cdef const int[:, ::1] p1 = parent1.operation_2d_array
    cdef const int[:, ::1] p2 = parent2.operation_2d_array

    if rng is None:
        rng = _default_rng
    cdef bitgen_t *bitgen = rng.bitgen

    cdef Py_ssize_t num_operations = p1.shape[0]
    if num_operations < 2:
        raise ValueError('crossover needs solutions with at least two operations')

    # the block is p1[block_start:block_end], it has up to num_operations - 1 operations and may be empty
    cdef Py_ssize_t block_start = random_below(bitgen, num_operations - 1)
    cdef Py_ssize_t block_end = block_start + <Py_ssize_t> random_below(bitgen, num_operations - block_start)

    if p2.shape[0] != num_operations or p1.shape[1] != 4 or p2.shape[1] != 4:
        raise ValueError(_NOT_THE_SAME_INSTANCE)

    data = parent1.data
    cdef const double[:, ::1] task_processing_times_matrix = data.task_processing_times_matrix
    cdef Py_ssize_t num_jobs = dependency_matrix_index_encoding.shape[0]
    # a solution has every task once
    cdef Py_ssize_t num_tasks = num_operations
    cdef Py_ssize_t row, top_index, bottom_index, i, num_in_block = 0
    cdef int job_id

    # The child is written into the array that its Solution keeps, without a copy on the way.
    child_operations = _new_array((num_operations, 4), _intc)
    cdef int[:, ::1] child = child_operations

    # One block of memory for both work arrays, see compute_makespans. The ints come first.
    cdef char * memory = <char *> PyMem_Malloc(sizeof(int) * (num_jobs + num_operations) + num_tasks)
    if memory == NULL:
        raise MemoryError()

    # sequence number of the first operation of each job in the block
    cdef int * first_sequence_in_block = <int *> memory

    # where each operation of parent2 goes: -1 above the block, 0 nowhere because it is in the block, 1 below it
    cdef int * placement = first_sequence_in_block + num_jobs

    # tasks that are in the block
    cdef char * in_block = <char *> (placement + num_operations)

    try:
        for i in range(num_jobs):
            first_sequence_in_block[i] = NOT_IN_BLOCK
        memset(in_block, 0, num_tasks)

        for row in range(block_start, block_end):
            job_id = p1[row, 0]
            in_block[_task_index(dependency_matrix_index_encoding, job_id, p1[row, 1], num_tasks)] = 1
            if first_sequence_in_block[job_id] == NOT_IN_BLOCK:
                first_sequence_in_block[job_id] = p1[row, 2]

        # the number of operations above the block says where the block starts in the child
        top_index = 0
        for row in range(num_operations):
            job_id = p2[row, 0]
            if in_block[_task_index(dependency_matrix_index_encoding, job_id, p2[row, 1], num_tasks)]:
                placement[row] = 0
                num_in_block += 1
            elif first_sequence_in_block[job_id] == NOT_IN_BLOCK or p2[row, 2] <= first_sequence_in_block[job_id]:
                placement[row] = -1
                top_index += 1
            else:
                placement[row] = 1

        # A parent whose operations were assigned can have a task twice and another one not at all. The child would
        # get more operations than there is room for.
        if num_in_block != block_end - block_start:
            raise ValueError(_NOT_THE_SAME_INSTANCE)

        bottom_index = top_index
        for row in range(block_start, block_end):
            child[bottom_index, 0] = p1[row, 0]
            child[bottom_index, 1] = p1[row, 1]
            child[bottom_index, 2] = p1[row, 2]
            child[bottom_index, 3] = p1[row, 3]
            bottom_index += 1

        top_index = 0
        for row in range(num_operations):
            if placement[row] < 0:
                i = top_index
                top_index += 1
            elif placement[row] > 0:
                i = bottom_index
                bottom_index += 1
            else:
                continue
            child[i, 0] = p2[row, 0]
            child[i, 1] = p2[row, 1]
            child[i, 2] = p2[row, 2]
            child[i, 3] = p2[row, 3]
    finally:
        PyMem_Free(memory)

    # mutation: two operators, each with the same probability and independent of the other
    if random_double(bitgen) < probability_mutate:
        _change_machine(child, dependency_matrix_index_encoding, task_processing_times_matrix, rng)
    if random_double(bitgen) < probability_mutate:
        _move_operation(child, rng)

    # What Solution(data, child_operations) does, without the second look at every argument: the child has the
    # operations of its parents, so it is complete, and the makespan is computed without a detour through Python.
    cdef double[::1] machine_makespans = _new_array(task_processing_times_matrix.shape[1])
    cdef double makespan = compute_makespans(
        child,
        task_processing_times_matrix,
        data.sequence_dependency_matrix,
        dependency_matrix_index_encoding,
        machine_makespans,
    )
    child_operations.setflags(write=False)
    return Solution._from_schedule(data, child_operations, machine_makespans, makespan)
