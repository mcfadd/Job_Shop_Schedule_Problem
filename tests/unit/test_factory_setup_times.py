"""SolutionFactory respects setup times of -1: its solutions are feasible, and it says so if it finds none."""

import numpy as np
import pandas as pd
import pytest

from JSSP import SolutionFactory, SpreadsheetData
from JSSP.exception import InfeasibleSolutionException

GENERATORS = ['get_solution', 'get_shortest_process_time_first_solution', 'get_longest_process_time_first_solution']
PROCESSING_TIME_GENERATORS = [
    pytest.param('get_shortest_process_time_first_solution', min, id='shortest'),
    pytest.param('get_longest_process_time_first_solution', max, id='longest'),
]


def make_data(job_tasks, forbidden, machines=2):
    """
    Builds an instance with setup times of 0, and of -1 for the pairs in forbidden.

    :param job_tasks: rows of (job, task, sequence, usable machines, pieces)
    :param forbidden: pairs of (task, task before it on the machine), each task as 'job_task'
    """
    labels = [f'{job}_{task}' for job, task, *_ in job_tasks]
    matrix = pd.DataFrame(np.zeros((len(labels), len(labels)), dtype=int), columns=labels)
    for task, task_before in forbidden:
        matrix.loc[labels.index(task), task_before] = -1
    matrix.insert(0, 'label', labels)

    return SpreadsheetData(
        matrix,
        pd.DataFrame({'Machine': range(machines), 'RunSpeed': [10] * machines}),
        pd.DataFrame(job_tasks, columns=['Job', 'Task', 'Sequence', 'Usable_Machines', 'Pieces']),
    )


def average_processing_time(data, job_id, task_id):
    processing_times = data.task_processing_times_matrix[data.job_task_index_matrix[job_id, task_id]]
    return processing_times[processing_times != -1].mean()


def assert_follows_processing_time_rule(data, solution, first):
    """
    Replays the solution. Every operation has to be the one with the shortest (first=min) or longest (first=max)
    average processing time among the tasks that could have been scheduled at that point.
    """
    index = data.job_task_index_matrix
    last_on_machine = [None] * data.total_number_of_machines
    scheduled = set()

    def can_follow(job_id, task_id, machine):
        before = last_on_machine[machine]
        return before is None or data.sequence_dependency_matrix[index[job_id, task_id], index[before]] >= 0

    for job_id, task_id, _, machine in solution.operation_2d_array.tolist():
        candidates = []
        for job in data.jobs:
            left = [task for task in job.get_tasks() if (job.get_job_id(), task.get_task_id()) not in scheduled]
            for task in left:
                is_available = task.get_sequence() == min(t.get_sequence() for t in left)
                if is_available and any(
                    can_follow(job.get_job_id(), task.get_task_id(), m) for m in task.get_usable_machines()
                ):
                    candidates.append(average_processing_time(data, job.get_job_id(), task.get_task_id()))

        assert can_follow(job_id, task_id, machine)
        assert average_processing_time(data, job_id, task_id) == first(candidates)
        last_on_machine[machine] = (job_id, task_id)
        scheduled.add((job_id, task_id))


@pytest.mark.parametrize('generator, first', PROCESSING_TIME_GENERATORS)
def test_processing_time_rule_with_setup_times(csv_data, generator, first):
    """This instance forbids a task after one of the same job that is two or more sequence numbers before it."""
    factory = SolutionFactory(csv_data)

    for _ in range(40):
        solution = getattr(factory, generator)()  # raised IndexError now and then, more often for the shortest
        assert_follows_processing_time_rule(csv_data, solution, first)


@pytest.mark.parametrize('generator, first', PROCESSING_TIME_GENERATORS)
def test_task_waits_until_one_of_its_machines_allows_it(generator, first):
    """
    Task 0_2 may not follow 0_0 on machine 0, its only machine. Job 1 has the longest task and job 2 the shortest, so
    in both orders 0_2 is the next task at a point where it cannot be scheduled, and has to come later.
    """
    data = make_data(
        [(0, 0, 0, '[0]', 20), (0, 1, 1, '[1]', 20), (0, 2, 2, '[0]', 20), (1, 0, 0, '[0]', 50), (2, 0, 0, '[0]', 10)],
        forbidden=[('0_2', '0_0')],
    )

    solution = getattr(SolutionFactory(data), generator)()

    assert_follows_processing_time_rule(data, solution, first)
    assert solution.operation_2d_array[-1].tolist() == [0, 2, 2, 0]


@pytest.mark.parametrize('generator, first', PROCESSING_TIME_GENERATORS)
def test_machine_is_chosen_among_those_that_allow_the_task(generator, first):
    """Task 0_2 may not follow 0_0 on machine 0, but it has machine 1 as well."""
    data = make_data(
        [(0, 0, 0, '[0]', 20), (0, 1, 1, '[1]', 20), (0, 2, 2, '[0 1]', 20)],
        forbidden=[('0_2', '0_0')],
    )
    factory = SolutionFactory(data)

    for _ in range(30):  # chose machine 0 for every other solution, and then raised IndexError
        solution = getattr(factory, generator)()
        assert solution.operation_2d_array.tolist() == [[0, 0, 0, 0], [0, 1, 1, 1], [0, 2, 2, 1]]


@pytest.mark.parametrize('generator', GENERATORS)
def test_setup_times_between_jobs_are_respected(generator):
    """
    A setup time of -1 between tasks of different jobs: 1_0 may not follow 0_0 on machine 0, which both can use.

    The random generator draws again if a task is not allowed on a machine. It gives up only if it draws the one
    forbidden combination 51 times in a row, 100 times over, which does not happen.
    """
    data = make_data([(0, 0, 0, '[0]', 20), (1, 0, 0, '[0 1]', 30)], forbidden=[('1_0', '0_0')])
    factory = SolutionFactory(data)

    for _ in range(30):  # raised InfeasibleSolutionException for the order 0_0, 1_0 on machine 0
        operations = getattr(factory, generator)().operation_2d_array.tolist()
        assert operations != [[0, 0, 0, 0], [1, 0, 0, 0]]


@pytest.mark.parametrize('generator', GENERATORS)
def test_instance_without_a_feasible_solution(generator):
    """Task 0_2 may not follow 0_0 on its only machine, and nothing else can run in between."""
    data = make_data(
        [(0, 0, 0, '[0]', 20), (0, 1, 1, '[1]', 20), (0, 2, 2, '[0]', 20)],
        forbidden=[('0_2', '0_0')],
    )

    # was a RecursionError (random) or an IndexError (processing time)
    with pytest.raises(InfeasibleSolutionException, match='No feasible solution was found in 100 attempts'):
        getattr(SolutionFactory(data), generator)()


def test_processing_time_rule_that_leads_to_a_dead_end():
    """1_0 may not follow 0_0 on the only machine, but 0_0 is shorter. The other generators find the one feasible order."""
    data = make_data([(0, 0, 0, '[0]', 20), (1, 0, 0, '[0]', 30)], forbidden=[('1_0', '0_0')], machines=1)
    factory = SolutionFactory(data)

    with pytest.raises(InfeasibleSolutionException, match='or none that this method can find'):
        factory.get_shortest_process_time_first_solution()

    for solution in factory.get_longest_process_time_first_solution(), factory.get_solution():
        assert solution.operation_2d_array.tolist() == [[1, 0, 0, 0], [0, 0, 0, 0]]
