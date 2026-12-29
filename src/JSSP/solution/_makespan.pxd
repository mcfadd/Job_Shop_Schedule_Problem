# The makespan evaluation for the other extension modules of JSSP, which call it without going through Python.

cdef double compute_makespans(const int[:, ::1] operation_2d_array,
                              const double[:, ::1] task_processing_times_matrix,
                              const int[:, ::1] sequence_dependency_matrix,
                              const int[:, ::1] job_task_index_matrix,
                              double[::1] machine_makespans) except? -1.0
