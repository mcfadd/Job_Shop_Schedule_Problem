from ..exception import InfeasibleSolutionException
cimport cython
import numpy as np
from cpython.mem cimport PyMem_Malloc, PyMem_Free
from libc.string cimport memset


@cython.boundscheck(False)
@cython.wraparound(False)
@cython.nonecheck(False)
@cython.cdivision(True)
cdef double compute_makespans(const int[:, ::1] operation_2d_array,
                              const double[:, ::1] task_processing_times_matrix,
                              const int[:, ::1] sequence_dependency_matrix,
                              const int[:, ::1] job_task_index_matrix,
                              double[::1] machine_makespans) except? -1.0:
    """
    Computes the makespan of every machine into machine_makespans, which has one element per machine, and returns the
    largest of them. See compute_machine_makespans for the parameters and for what makes a solution infeasible.

    :raise: InfeasibleSolutionException if the solution is infeasible
    :raise: ValueError if operation_2d_array has fewer than 4 columns
    """
    # more columns do no harm, with fewer the loop below would read outside of the array
    if operation_2d_array.shape[1] < 4:
        raise ValueError(
            f'an operation has {operation_2d_array.shape[1]} numbers, expected the 4 numbers '
            '[job_id, task_id, sequence, machine]'
        )

    cdef Py_ssize_t num_jobs = job_task_index_matrix.shape[0]
    cdef Py_ssize_t num_machines = task_processing_times_matrix.shape[1]
    cdef Py_ssize_t num_tasks = task_processing_times_matrix.shape[0]

    # One block of memory for all the work arrays: a search calls this function for every candidate, and six
    # allocations took longer than the loop below on a small instance. The doubles come first, so that every
    # array is aligned.
    cdef char * memory = <char *> PyMem_Malloc(
        sizeof(double) * 2 * num_jobs + sizeof(int) * (num_jobs + 2 * num_machines) + num_tasks
    )
    if memory == NULL:
        raise MemoryError()

    # end time of the latest operation of each job
    cdef double * job_end_memory = <double *> memory

    # end time of all operations of each job with a lower sequence number than the one it is at
    cdef double * prev_job_end_memory = job_end_memory + num_jobs

    # sequence number of the latest operation of each job
    cdef int * job_seq_memory = <int *> (prev_job_end_memory + num_jobs)

    # job and task of the latest operation on each machine
    cdef int * machine_jobs_memory = job_seq_memory + num_jobs
    cdef int * machine_tasks_memory = machine_jobs_memory + num_machines

    # tasks that are scheduled already
    cdef char * task_scheduled_memory = <char *> (machine_tasks_memory + num_machines)

    cdef Py_ssize_t row, i
    cdef int job_id, task_id, sequence, machine, setup, cur_task_index, prev_task_index
    cdef double wait, runtime, machine_end, makespan

    # The memory is freed in the finally block, so that it is also released when the solution turns out to be
    # infeasible. The search algorithms reject infeasible candidates all the time.
    try:
        for i in range(num_machines):
            machine_jobs_memory[i] = -1
            machine_tasks_memory[i] = -1
            machine_makespans[i] = 0.0

        for i in range(num_jobs):
            job_seq_memory[i] = 0
            job_end_memory[i] = 0.0
            prev_job_end_memory[i] = 0.0

        memset(task_scheduled_memory, 0, num_tasks)

        for row in range(operation_2d_array.shape[0]):

            job_id = operation_2d_array[row, 0]
            task_id = operation_2d_array[row, 1]
            sequence = operation_2d_array[row, 2]
            machine = operation_2d_array[row, 3]

            # The checks of the operation itself come first: with a job, task or machine that does not exist, the
            # lines below would read outside of the matrices.
            if job_id < 0 or job_id >= num_jobs or task_id < 0 or task_id >= job_task_index_matrix.shape[1]:
                raise InfeasibleSolutionException(f'Job {job_id} has no task {task_id} (row {row})')

            cur_task_index = job_task_index_matrix[job_id, task_id]
            if cur_task_index < 0:
                raise InfeasibleSolutionException(f'Job {job_id} has no task {task_id} (row {row})')

            if machine < 0 or machine >= num_machines:
                raise InfeasibleSolutionException(
                    f'Job {job_id} task {task_id} is on machine {machine}, which does not exist (row {row})'
                )

            if task_scheduled_memory[cur_task_index]:
                raise InfeasibleSolutionException(f'Job {job_id} task {task_id} is scheduled more than once (row {row})')

            # a machine that cannot run the task has a processing time of -1
            runtime = task_processing_times_matrix[cur_task_index, machine]
            if runtime < 0:
                raise InfeasibleSolutionException(
                    f'Job {job_id} task {task_id} cannot run on machine {machine} (row {row})'
                )

            if machine_jobs_memory[machine] != -1:
                prev_task_index = job_task_index_matrix[machine_jobs_memory[machine], machine_tasks_memory[machine]]
                setup = sequence_dependency_matrix[cur_task_index, prev_task_index]
            else:
                setup = 0

            if setup < 0 or sequence < job_seq_memory[job_id]:
                raise InfeasibleSolutionException()

            if job_seq_memory[job_id] < sequence:
                prev_job_end_memory[job_id] = job_end_memory[job_id]

            machine_end = machine_makespans[machine]
            if prev_job_end_memory[job_id] <= machine_end:
                wait = 0
            else:
                wait = prev_job_end_memory[job_id] - machine_end

            # compute total added time and update memory modules
            # (the order of the additions is part of the result: floating point addition is not associative)
            machine_end += runtime + wait + setup
            machine_makespans[machine] = machine_end
            if machine_end > job_end_memory[job_id]:
                job_end_memory[job_id] = machine_end
            job_seq_memory[job_id] = sequence
            machine_jobs_memory[machine] = job_id
            machine_tasks_memory[machine] = task_id
            task_scheduled_memory[cur_task_index] = 1

    finally:
        PyMem_Free(memory)

    makespan = 0.0
    for i in range(num_machines):
        if machine_makespans[i] > makespan:
            makespan = machine_makespans[i]
    return makespan


cpdef double[::1] compute_machine_makespans(const int[:, ::1] operation_2d_array,
                                            const double[:, ::1] task_processing_times_matrix,
                                            const int[:, ::1] sequence_dependency_matrix,
                                            const int[:, ::1] job_task_index_matrix):
    """
    Computes a 1d nparray of all the machine's makespan times given a 2d nparray of operations, where an operation
    is a 1d nparray of integers in the form [job_id, task_id, sequence, machine].

    :type operation_2d_array: nparray
    :param operation_2d_array: nparray of operations to compute the machine makespans for
    
    :type task_processing_times_matrix: nparray
    :param task_processing_times_matrix: task processing times matrix from static Data
    
    :type sequence_dependency_matrix: nparray
    :param sequence_dependency_matrix: sequence dependency matrix from static Data
    
    :type job_task_index_matrix: nparray
    :param job_task_index_matrix: job task index matrix from static Data
    
    :rtype: nparray
    :returns: memory view of a 1d nparray of machine make span times, where makespan[i] = makespan of machine i
    :raise: InfeasibleSolutionException if the solution is infeasible: an operation that is not in the data, that is
        there more than once, that is on a machine which cannot run it, that comes before an operation of its job
        with a lower sequence number, or that follows an operation on its machine which the setup times do not allow
    """
    cdef double[::1] machine_makespans = np.empty(task_processing_times_matrix.shape[1])
    compute_makespans(
        operation_2d_array,
        task_processing_times_matrix,
        sequence_dependency_matrix,
        job_task_index_matrix,
        machine_makespans,
    )
    return machine_makespans


cpdef tuple compute_machine_makespans_and_makespan(const int[:, ::1] operation_2d_array,
                                                   const double[:, ::1] task_processing_times_matrix,
                                                   const int[:, ::1] sequence_dependency_matrix,
                                                   const int[:, ::1] job_task_index_matrix):
    """
    Does what compute_machine_makespans does and also returns the largest of the makespans, which is the makespan of
    the solution: finding it here is faster than max() of a memory view.

    :rtype: (nparray, float)
    :returns: memory view of a 1d nparray of machine make span times, and the makespan
    :raise: InfeasibleSolutionException if the solution is infeasible
    """
    cdef double[::1] machine_makespans = np.empty(task_processing_times_matrix.shape[1])
    cdef double makespan = compute_makespans(
        operation_2d_array,
        task_processing_times_matrix,
        sequence_dependency_matrix,
        job_task_index_matrix,
        machine_makespans,
    )
    return machine_makespans, makespan
