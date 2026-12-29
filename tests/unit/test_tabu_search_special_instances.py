"""
Tabu search on instances at the edges of the model. On some of them no operation can move, or hardly one.

The searches run in another process with a time limit. A search that does not end holds no interpreter lock that a
thread of the test could wait for, so only its process can be stopped.
"""

import multiprocessing
import traceback

import numpy as np
import pytest

from JSSP import SolutionFactory, SpreadsheetData
from JSSP.solution import Solution
from JSSP.tabu_search import TabuSearchAgent
from tests.conftest import CSV_FILES
from tests.made_up_instances import write_instance, write_random_instance
from tests.schedule_checker import check_solution, read_csv_instance

# seconds for the two searches of a test, which take a fraction of a second, and for the start of the process
TIME_LIMIT = 60

ITERATIONS = 300
RUNTIME = 0.2


def _search_process(connection):
    """
    Runs in the other process. For every instance it gets, it makes one search that is bounded by iterations and one
    that is bounded by time, and sends back the two agents or the traceback of an error.
    """
    while True:
        try:
            files, initial_operations, parameters = connection.recv()
            data = SpreadsheetData(*files)
            if initial_operations is None:
                initial_solution = SolutionFactory(data, seed=1).get_solution()
            else:
                initial_solution = Solution(data, np.array(initial_operations, dtype=np.intc))
            agents = [
                TabuSearchAgent(limit, time_condition, initial_solution, seed=5, benchmark=True, **parameters)
                for limit, time_condition in ((ITERATIONS, False), (RUNTIME, True))
            ]
            for agent in agents:
                agent.start()
            connection.send((agents, None))
        except EOFError:
            return
        except BaseException:
            connection.send((None, traceback.format_exc()))


class SearchProcess:
    """A process that is started when it is needed, and again after it had to be killed."""

    def __init__(self):
        self.process = self.connection = None

    def run(self, *job):
        if self.process is None:
            context = multiprocessing.get_context('spawn')
            self.connection, connection = context.Pipe()
            self.process = context.Process(target=_search_process, args=(connection,), daemon=True)
            self.process.start()
            connection.close()
        self.connection.send(job)
        if not self.connection.poll(TIME_LIMIT):
            self.stop()
            pytest.fail(f'the searches did not end within {TIME_LIMIT} seconds')
        return self.connection.recv()

    def stop(self):
        if self.process is not None:
            self.process.kill()
            self.process.join()
            self.connection.close()
            self.process = None


@pytest.fixture(scope='module')
def search_process():
    process = SearchProcess()
    yield process
    process.stop()


@pytest.fixture
def search(search_process):
    """
    Function that runs both searches on the instance of three csv files and checks what they return without JSSP.
    It returns the agent of the search that is bounded by iterations.
    """

    def run(files, initial_operations=None, **parameters):
        parameters = {'num_solutions_to_find': 3, 'probability_change_machine': 1.0, **parameters}
        agents, error = search_process.run(files, initial_operations, parameters)
        if error:
            pytest.fail(error)

        instance = read_csv_instance(*files)
        for agent in agents:
            makespans = [check_solution(instance, solution) for solution in agent.all_solutions]
            assert makespans == sorted(makespans)
            assert 1 <= len(agent.all_solutions) <= 3
            assert agent.best_solution is agent.all_solutions[0]
            assert agent.best_solution.makespan <= agent.initial_solution.makespan
            # no schedule twice: as machine sequences, since two operation lists can be the same schedule
            schedules = {
                tuple(
                    tuple(map(tuple, solution.operation_2d_array[solution.operation_2d_array[:, 3] == machine]))
                    for machine in range(len(solution.machine_makespans))
                )
                for solution in agent.all_solutions
            }
            assert len(schedules) == len(agent.all_solutions)
            assert agent.min_makespan_coordinates[1] == agent.best_solution.makespan
            assert agent.neighborhood_size_v_iter.max() <= max(agent.neighborhood_size, 2)
        assert agents[0].benchmark_iterations == ITERATIONS
        assert agents[1].benchmark_iterations > 0
        return agents[0]

    return run


def test_one_operation(tmp_path, search):
    agent = search(write_instance(tmp_path, [(0, 0, 0, [0], 30)], speeds=[10]))

    assert agent.best_solution is agent.initial_solution
    assert agent.all_solutions == [agent.initial_solution]
    assert agent.best_solution.makespan == 3


def test_one_operation_with_two_machines(tmp_path, search):
    agent = search(
        write_instance(tmp_path, [(0, 0, 0, [0, 1], 30)], speeds=[10, 30]), initial_operations=[[0, 0, 0, 0]]
    )

    # the two schedules that there are
    assert [solution.makespan for solution in agent.all_solutions] == [1, 3]


def test_two_jobs_with_one_operation(tmp_path, search):
    files = write_instance(tmp_path, [(0, 0, 0, [0, 1], 30), (1, 0, 0, [0, 1], 50)], speeds=[10, 10])

    agent = search(files, initial_operations=[[0, 0, 0, 0], [1, 0, 0, 0]])

    assert agent.initial_solution.makespan == 8
    assert agent.best_solution.makespan == 5


def test_single_job(tmp_path, search):
    speeds = [10, 5, 20]
    job_tasks = [(0, task, task, [task % 3, (task + 1) % 3], 10 * (task + 1)) for task in range(6)]

    agent = search(write_instance(tmp_path, job_tasks, speeds))

    # its operations follow each other, each on its faster machine
    assert agent.best_solution.makespan == sum(
        pieces / max(speeds[machine] for machine in machines) for *_, machines, pieces in job_tasks
    )


def test_single_job_without_a_choice_of_machines(tmp_path, search):
    """No operation can move."""
    job_tasks = [(0, task, task, [task % 2], 10) for task in range(5)]

    agent = search(write_instance(tmp_path, job_tasks, speeds=[10, 10]))

    assert agent.all_solutions == [agent.initial_solution]
    assert agent.best_solution.makespan == 5


def test_probability_of_zero_keeps_every_operation_on_its_machine(tmp_path, search):
    """No operation can move on its own machine, which is where the search tries a random move."""
    job_tasks = [(0, task, task, [0, 1], 30) for task in range(4)]
    files = write_instance(tmp_path, job_tasks, speeds=[10, 30])

    agent = search(files, [[0, task, task, 0] for task in range(4)], probability_change_machine=0)

    # the other machine would be three times as fast
    assert agent.all_solutions == [agent.initial_solution]
    assert (agent.seed_solution_makespan_v_iter == 12).all()


def test_one_machine(tmp_path, search):
    job_tasks = [(job, task, task, [0], 10 + job) for job in range(4) for task in range(3)]

    agent = search(write_instance(tmp_path, job_tasks, speeds=[1]))

    # every order of the operations takes the same time
    assert agent.best_solution is agent.initial_solution
    assert agent.best_solution.makespan == 3 * (10 + 11 + 12 + 13)
    assert len(agent.all_solutions) == 3


def test_tasks_with_a_single_usable_machine(tmp_path, search):
    """A job shop that is not flexible: three jobs that visit three machines in different orders."""
    machines = [[0, 1, 2], [1, 2, 0], [2, 0, 1]]
    pieces = [[30, 20, 20], [20, 50, 40], [40, 30, 10]]
    job_tasks = [(job, task, task, [machines[job][task]], pieces[job][task]) for job in range(3) for task in range(3)]
    # one job after the other
    initial_operations = [[job, task, task, machines[job][task]] for job in range(3) for task in range(3)]

    agent = search(write_instance(tmp_path, job_tasks, speeds=[10, 10, 10]), initial_operations)

    # the longest job takes 11
    assert agent.initial_solution.makespan == 20
    assert 11 <= agent.best_solution.makespan < 20


@pytest.mark.parametrize('pieces', [[0, 0], [0, 40]], ids=['all', 'some'])
def test_processing_times_of_zero(tmp_path, search, pieces):
    job_tasks = [(job, task, task, [0, 1], pieces[(job + task) % 2]) for job in range(4) for task in range(3)]

    agent = search(write_instance(tmp_path, job_tasks, speeds=[10, 20]))

    if pieces == [0, 0]:
        assert agent.best_solution is agent.initial_solution
        assert agent.best_solution.makespan == 0
        assert len(agent.all_solutions) == 3


def test_shared_sequence_numbers(tmp_path, search):
    """The three tasks in the middle of every job can run at the same time."""
    sequences = [0, 1, 1, 1, 2]
    job_tasks = [(job, task, sequences[task], [0, 1, 2, 3], 100 + 10 * task) for job in range(3) for task in range(5)]

    agent = search(write_instance(tmp_path, job_tasks, speeds=[10, 10, 10, 10]))

    assert agent.best_solution.makespan < agent.initial_solution.makespan
    # a job takes at least its first, its longest middle and its last task
    assert agent.best_solution.makespan >= 10 + 13 + 14


def test_setup_times(tmp_path, search):
    job_tasks = [(job, task, task, [0, 1, 2], 100) for job in range(4) for task in range(3)]

    def setup_time(row, column):
        # short between tasks of the same position in their jobs
        return 2 if job_tasks[row][1] == job_tasks[column][1] else 30

    agent = search(write_instance(tmp_path, job_tasks, [10, 10, 10], setup_time))

    assert agent.best_solution.makespan < agent.initial_solution.makespan


@pytest.mark.parametrize('in_a_job, between_jobs', [(0.5, 0), (0, 0.15), (0.5, 0.15)], ids=['job', 'jobs', 'both'])
def test_forbidden_pairs(tmp_path, search, in_a_job, between_jobs):
    files = write_random_instance(tmp_path, 7, forbidden_in_a_job=in_a_job, forbidden_between_jobs=between_jobs)

    agent = search(files)

    assert agent.best_solution.makespan < agent.initial_solution.makespan


def lanes(tmp_path, usable_machines):
    """
    Ten jobs of one task each on two machines. A task may only follow the one with the number before its own, so
    a machine can only have a row of tasks with rising numbers.
    """
    job_tasks = [(job, 0, 0, usable_machines(job), 10 * (1 + job % 3)) for job in range(10)]
    files = write_instance(tmp_path, job_tasks, [10, 10], lambda row, column: 0 if row == column + 1 else -1)
    return files, [[job, 0, 0, 0 if job < 8 else 1] for job in range(10)]


def test_forbidden_pairs_that_leave_hardly_a_move(tmp_path, search):
    """Only the last task of the first machine can move, to the front of the second machine."""
    files, initial_operations = lanes(tmp_path, lambda job: [0, 1])

    agent = search(files, initial_operations)

    # tasks 0 to 7 take 15, tasks 8 and 9 take 4: the best the search can do is to move tasks 5, 6 and 7
    assert agent.initial_solution.makespan == 15
    assert agent.best_solution.makespan == 10


def test_forbidden_pairs_that_leave_no_move(tmp_path, search):
    files, initial_operations = lanes(tmp_path, lambda job: [0] if job < 8 else [1])

    agent = search(files, initial_operations)

    assert agent.all_solutions == [agent.initial_solution]


def test_critical_path_that_cannot_change(tmp_path, search):
    """The long task is the critical path and has no other place. Then a random operation moves."""
    job_tasks = [(0, 0, 0, [0], 100), (1, 0, 0, [1], 10), (2, 0, 0, [1], 10)]

    agent = search(write_instance(tmp_path, job_tasks, [1, 1]))

    # the two orders of the short tasks
    assert [solution.makespan for solution in agent.all_solutions] == [100, 100]


def test_initial_solution_that_is_optimal(tmp_path, search):
    """Four jobs of two tasks on four machines, each job on a machine pair of its own."""
    job_tasks = [(job, task, task, [0, 1, 2, 3], 50) for job in range(4) for task in range(2)]
    initial_operations = [[job, task, task, job] for task in range(2) for job in range(4)]

    agent = search(write_instance(tmp_path, job_tasks, [10, 10, 10, 10]), initial_operations)

    assert agent.best_solution is agent.initial_solution
    assert agent.best_solution.makespan == 10
    # the search went on and has seen other schedules that are as good
    assert [solution.makespan for solution in agent.all_solutions] == [10, 10, 10]


def test_processing_times_that_are_not_whole_numbers(tmp_path, search):
    job_tasks = [
        (job, task, task, [0, 1, 2], None, [0.1 * (job + 1), 1 / 3 + task, 2.7 - 0.3 * job])
        for job in range(5)
        for task in range(3)
    ]

    agent = search(write_instance(tmp_path, job_tasks, [1, 1, 1]))

    assert agent.best_solution.makespan < agent.initial_solution.makespan


def test_setup_times_example(search):
    agent = search(CSV_FILES, num_solutions_to_find=3, tabu_list_size=20)

    assert agent.best_solution.makespan < agent.initial_solution.makespan


@pytest.mark.parametrize(
    'parameters', [{'tabu_list_size': 0}, {'neighborhood_size': 1}, {'reset_threshold': 0}], ids=str
)
def test_smallest_parameters(tmp_path, search, parameters):
    agent = search(write_random_instance(tmp_path, 3), **parameters)

    assert agent.best_solution.makespan < agent.initial_solution.makespan
