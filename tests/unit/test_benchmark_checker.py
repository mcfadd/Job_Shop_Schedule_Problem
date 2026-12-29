"""
The published benchmark numbers rest on run_benchmark.verify_schedule, which re-derives a makespan
without using JSSP. These tests check that it agrees with JSSP on valid schedules and refuses broken ones.
"""

import importlib.util

import pytest

from JSSP import FJSData
from JSSP.solution import SolutionFactory
from tests.util import fjs_data, project_root

# benchmarks/ is a folder of scripts, not a package, so the module is loaded from its path
_spec = importlib.util.spec_from_file_location('run_benchmark', project_root / 'benchmarks' / 'run_benchmark.py')
run_benchmark = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_benchmark)

mk01 = fjs_data / 'Brandimarte/Brandimarte_Mk01.fjs'

instances = pytest.mark.parametrize('instance', ['Mk01', 'Mk04', 'Mk08'])


def _as_lists(solution):
    return [[int(value) for value in row] for row in solution.operation_2d_array]


@pytest.fixture
def jobs():
    return run_benchmark.parse_fjs(mk01)


@pytest.fixture
def operations():
    """
    A valid schedule of the jobs fixture. Every test gets its own and may break it.
    """
    return _as_lists(SolutionFactory(FJSData(mk01)).get_solution())


@instances
def test_parser_agrees_with_fjs_data(instance):
    path = fjs_data / 'Brandimarte' / f'Brandimarte_{instance}.fjs'
    data = FJSData(path)
    jobs = run_benchmark.parse_fjs(path)

    assert data.total_number_of_jobs == len(jobs)
    assert data.total_number_of_tasks == sum(len(job) for job in jobs)
    for job_id, job in enumerate(jobs):
        for task_id, durations in enumerate(job):
            for machine in range(data.total_number_of_machines):
                # FJSData marks a machine that cannot run a task with -1
                assert durations.get(machine, -1) == data.get_runtime(job_id, task_id, machine), (
                    f'job {job_id} task {task_id} machine {machine}'
                )


@instances
def test_makespan_agrees_with_jssp(instance):
    path = fjs_data / 'Brandimarte' / f'Brandimarte_{instance}.fjs'
    jobs = run_benchmark.parse_fjs(path)
    for solution in SolutionFactory(FJSData(path)).get_n_solutions(20):
        assert solution.makespan == run_benchmark.verify_schedule(jobs, _as_lists(solution))


def test_missing_task_is_rejected(jobs, operations):
    operations.pop()
    with pytest.raises(ValueError, match='tasks are scheduled'):
        run_benchmark.verify_schedule(jobs, operations)


def test_task_out_of_order_is_rejected(jobs, operations):
    second = next(i for i, operation in enumerate(operations) if operation[1] == 1)
    first = next(
        i for i, operation in enumerate(operations) if operation[0] == operations[second][0] and operation[1] == 0
    )
    operations[first], operations[second] = operations[second], operations[first]
    with pytest.raises(ValueError, match='out of order'):
        run_benchmark.verify_schedule(jobs, operations)


def test_task_on_wrong_machine_is_rejected(jobs, operations):
    all_machines = {machine for job in jobs for task in job for machine in task}
    index, wrong_machine = next(
        (i, min(all_machines - set(jobs[job][task])))
        for i, (job, task, _, _) in enumerate(operations)
        if all_machines - set(jobs[job][task])
    )
    operations[index][3] = wrong_machine
    with pytest.raises(ValueError, match='cannot run on machine'):
        run_benchmark.verify_schedule(jobs, operations)


def test_published_results_verify():
    # raises SystemExit if a stored schedule does not reproduce its reported makespan
    run_benchmark.verify_results(run_benchmark.DEFAULT_OUTPUT)
