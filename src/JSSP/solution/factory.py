from typing import Any

import numpy as np

from .._rng import Rng
from .._types import AnyInt, Seed
from ..data import Data, Task
from ..exception import InfeasibleSolutionException
from ..util import Heap
from .solution import Solution

# A solution is built by adding one operation after the other. If the setup times forbid every operation that is left,
# the attempt is given up and a new one starts with other random choices. This is the number of attempts.
_MAX_ATTEMPTS = 100

_NO_SOLUTION_MESSAGE = (
    f'No feasible solution was found in {_MAX_ATTEMPTS} attempts. The setup times of -1 in the sequence dependency '
    'matrix may allow no order of the tasks, or none that this method can find.'
)


class SolutionFactory:
    """
    Factory class for generating Solution instances.

    The solutions are feasible: no task follows another one on a machine if the setup time for that is -1. Every
    method raises InfeasibleSolutionException if it does not find such a solution in 100 attempts. That does not prove
    that there is none, because a method looks only at the next task and not further ahead. The methods with a
    processing time rule fail more easily: only the machines are random there, so they cannot avoid a dead end that
    the rule itself leads to. Use get_solution for such an instance.

    The random choices come from a generator that belongs to the factory. Two factories with the same seed return the
    same solutions in the same order. A copy of a factory, e.g. in another process, goes on with the same solutions as
    the original.

    :type data: Data
    :param data: JSSP instance data

    :type seed: None | int | [int] | numpy.random.SeedSequence
    :param seed: seed of the random number generator, None takes entropy from the operating system
    """

    def __init__(self, data: Data, seed: Seed | Rng = None) -> None:
        self.jssp_instance_data = data
        # a search hands over its own generator instead of a seed for the solutions that it needs on its way
        self._rng = seed if isinstance(seed, Rng) else Rng(seed)

    def get_n_solutions(self, n: int) -> list[Solution]:
        """
        Gets n random Solution instances.

        :type n: int
        :param n: number of Solutions to get

        :rtype: [Solution]
        :returns: n randomly generated Solution instances
        """
        return [self.get_solution() for _ in range(n)]

    def get_solution(self) -> Solution:
        """
        Gets a random Solution instance.

        :rtype: Solution
        :returns: randomly generated Solution instance
        """
        return self._generate_solution()

    def get_n_longest_process_time_first_solution(self, n: int) -> list[Solution]:
        """
        Gets n random Solution instances that are generated using longest processing time first criteria.

        :type n: int
        :param n: number of Solutions to get

        :rtype: [Solution]
        :returns: n randomly generated Solution instances
        """
        return [self._generate_solution_w_processing_time_criteria(lpt=True) for _ in range(n)]

    def get_longest_process_time_first_solution(self) -> Solution:
        """
        Gets a random Solution instance that is generated using longest processing time first criteria.

        :rtype: Solution
        :returns: randomly generated Solution instance
        """
        return self._generate_solution_w_processing_time_criteria(lpt=True)

    def get_n_shortest_process_time_first_solution(self, n: int) -> list[Solution]:
        """
        Gets n random Solution instances that are generated using shortest processing time first criteria.

        :type n: int
        :param n: number of Solutions to get

        :rtype: [Solution]
        :returns: n randomly generated Solution instances
        """
        return [self._generate_solution_w_processing_time_criteria(lpt=False) for _ in range(n)]

    def get_shortest_process_time_first_solution(self) -> Solution:
        """
        Gets a random Solution instance that is generated using shortest processing time first criteria.

        :rtype: Solution
        :returns: randomly generated Solution instance
        """
        return self._generate_solution_w_processing_time_criteria(lpt=False)

    def _is_allowed_on_machine(
        self, task: Task, machine: AnyInt, last_task_scheduled_on_machine: list[Task | None]
    ) -> bool:
        """
        Checks if a task can be the next one on a machine, i.e. if its setup time after the last task there is not -1.

        :type task: Task
        :param task: task to schedule

        :type machine: int
        :param machine: machine to schedule the task on

        :type last_task_scheduled_on_machine: [Task]
        :param last_task_scheduled_on_machine: the last task that was scheduled on each machine, None for an idle machine

        :rtype: bool
        :returns: True if the task can be scheduled on the machine next
        """
        last_task = last_task_scheduled_on_machine[machine]
        if last_task is None:
            return True
        index_matrix = self.jssp_instance_data.job_task_index_matrix
        return bool(
            self.jssp_instance_data.sequence_dependency_matrix[
                index_matrix[task.job_id, task.task_id],
                index_matrix[last_task.job_id, last_task.task_id],
            ]
            >= 0
        )

    def _generate_solution(self) -> Solution:
        """
        Generates a random Solution instance.

        :rtype: Solution
        :returns: randomly generated Solution instance

        :raise: InfeasibleSolutionException if no feasible solution was found
        """
        for _ in range(_MAX_ATTEMPTS):
            operation_list = self._generate_operation_list()
            if operation_list is not None:
                return Solution(self.jssp_instance_data, np.array(operation_list, dtype=np.intc))

        raise InfeasibleSolutionException(_NO_SOLUTION_MESSAGE)

    def _generate_operation_list(self) -> list[list[AnyInt]] | None:
        """
        Makes one attempt to generate the operations of a random solution.

        :rtype: [[int]]
        :returns: operations in the form [job_id, task_id, sequence, machine], or None if the attempt got stuck
        """
        rng = self._rng
        operation_list: list[list[AnyInt]] = []
        last_task_scheduled_on_machine: list[Task | None] = [None] * self.jssp_instance_data.total_number_of_machines
        available = {
            job.job_id: [task for task in job.tasks if task.sequence == 0] for job in self.jssp_instance_data.jobs
        }

        while 0 < len(available):
            get_unstuck = 0
            rand_job_id = rng.choice(list(available.keys()))
            rand_task = rng.choice(available[rand_job_id])
            rand_machine = rng.choice(rand_task.usable_machines)

            # A setup time of -1 says that the task must not follow the last one on the machine, so draw again.
            # It may be that no task which is left can go anywhere. That is not looked for, the attempt is given up
            # after a number of draws instead.
            while not self._is_allowed_on_machine(rand_task, rand_machine, last_task_scheduled_on_machine):
                rand_job_id = rng.choice(list(available.keys()))
                rand_task = rng.choice(available[rand_job_id])
                rand_machine = rng.choice(rand_task.usable_machines)
                get_unstuck += 1
                if get_unstuck > 50:
                    return None

            available[rand_job_id].remove(rand_task)
            if len(available[rand_job_id]) == 0:
                if rand_task.sequence == self.jssp_instance_data.get_job(rand_job_id).max_sequence:
                    # all of the tasks in the job have been scheduled
                    del available[rand_job_id]
                else:
                    # add all the tasks in the same job with the next sequence number
                    available[rand_job_id] = [
                        t
                        for t in self.jssp_instance_data.get_job(rand_job_id).tasks
                        if t.sequence == rand_task.sequence + 1
                    ]

            last_task_scheduled_on_machine[rand_machine] = rand_task
            operation_list.append([rand_job_id, rand_task.task_id, rand_task.sequence, rand_machine])

        return operation_list

    def _generate_solution_w_processing_time_criteria(self, lpt: bool) -> Solution:
        """
        Generates a random Solution instance with either shortest or longest processing time first criteria.

        The next task is always the one with the shortest (longest) average processing time among those that are
        available, i.e. whose predecessors in the job are scheduled, and that can follow the last task of at least one
        of their machines. The machine is chosen at random.

        :type lpt: bool
        :param lpt: if True a random Solution with longest processing time first criteria is returned

        :rtype: Solution
        :returns: randomly generated Solution instance

        :raise: InfeasibleSolutionException if no feasible solution was found
        """
        for _ in range(_MAX_ATTEMPTS):
            operation_list = self._generate_operation_list_w_processing_time_criteria(lpt)
            if operation_list is not None:
                return Solution(self.jssp_instance_data, np.array(operation_list, dtype=np.intc))

        raise InfeasibleSolutionException(_NO_SOLUTION_MESSAGE)

    def _generate_operation_list_w_processing_time_criteria(self, lpt: bool) -> list[list[AnyInt]] | None:
        """
        Makes one attempt to generate the operations of a solution with processing time criteria.

        :type lpt: bool
        :param lpt: if True the task with the longest processing time is first

        :rtype: [[int]]
        :returns: operations in the form [job_id, task_id, sequence, machine], or None if the attempt got stuck
        """
        operation_list: list[list[AnyInt]] = []
        last_task_scheduled_on_machine: list[Task | None] = [None] * self.jssp_instance_data.total_number_of_machines
        available_heap = _JobTaskHeap(self.jssp_instance_data, max_heap=lpt)

        while 0 < len(available_heap):
            # A setup time of -1 says that a task must not follow the last one on a machine. The first task in the order
            # of the heap that has a machine left is scheduled. Choosing the machine first and then looking for a task
            # that fits passed over tasks that had another machine, and ran out of tasks.
            tmp_task_list = []
            allowed_machines: list[AnyInt] = []
            while len(allowed_machines) == 0:
                if len(available_heap) == 0:
                    # none of the available tasks can go anywhere, other machines for the earlier tasks may avoid this
                    return None

                rand_task = available_heap.pop()
                # save the task that was removed in case it cannot be scheduled
                tmp_task_list.append(rand_task)
                allowed_machines = [
                    machine
                    for machine in rand_task.usable_machines
                    if self._is_allowed_on_machine(rand_task, machine, last_task_scheduled_on_machine)
                ]

            rand_job_id = rand_task.job_id
            rand_machine = self._rng.choice(allowed_machines)

            # add the tasks that were removed but could not be scheduled back
            for task in tmp_task_list[:-1]:
                available_heap.push(task)

            if len(available_heap.dict[rand_job_id]) == 0:
                if rand_task.sequence == self.jssp_instance_data.get_job(rand_job_id).max_sequence:
                    # all of the tasks in the job have been scheduled
                    del available_heap.dict[rand_job_id]
                else:
                    # add all the tasks in the same job with the next sequence number
                    for t in self.jssp_instance_data.get_job(rand_job_id).tasks:
                        if t.sequence == rand_task.sequence + 1:
                            available_heap.push(t)

            last_task_scheduled_on_machine[rand_machine] = rand_task
            operation_list.append([rand_job_id, rand_task.task_id, rand_task.sequence, rand_machine])

        return operation_list


"""
Data structures
"""


# push and pop take and return a Task, the elements of the heap are TaskWrappers
class _JobTaskHeap(Heap[Any]):
    def __init__(self, data: Data, max_heap: bool = False) -> None:
        super().__init__(max_heap)
        self.data = data
        self.dict: dict[int, list[Task]] = {}
        for job in data.jobs:
            self.dict[job.job_id] = []
            for task in job.tasks:
                if task.sequence == 0:
                    self.push(task)

    def push(self, task: Task) -> None:
        super().push(TaskWrapper(self.data, task))
        self.dict[task.job_id].append(task)

    def pop(self) -> Task:
        task_wrapper = super().pop()
        task: Task = task_wrapper.val
        self.dict[task.job_id].remove(task)
        return task


class TaskWrapper:
    def __init__(self, data: Data, val: Task) -> None:
        self.data = data
        self.val = val

    def _get_avg_processing_time(self, other: 'TaskWrapper') -> tuple[float, float]:
        self_index = self.data.job_task_index_matrix[self.val.job_id, self.val.task_id]
        other_index = self.data.job_task_index_matrix[other.val.job_id, other.val.task_id]
        self_processing_times = [
            processing_time
            for processing_time in self.data.task_processing_times_matrix[self_index]
            if processing_time != -1
        ]
        other_processing_times = [
            processing_time
            for processing_time in self.data.task_processing_times_matrix[other_index]
            if processing_time != -1
        ]
        self_avg_processing_time = sum(self_processing_times) / len(self_processing_times)
        other_avg_processing_time = sum(other_processing_times) / len(other_processing_times)
        return other_avg_processing_time, self_avg_processing_time

    def __lt__(self, other: 'TaskWrapper') -> bool:
        other_avg_processing_time, self_avg_processing_time = self._get_avg_processing_time(other)
        return bool(self_avg_processing_time < other_avg_processing_time)

    def __gt__(self, other: 'TaskWrapper') -> bool:
        other_avg_processing_time, self_avg_processing_time = self._get_avg_processing_time(other)
        return bool(self_avg_processing_time > other_avg_processing_time)
