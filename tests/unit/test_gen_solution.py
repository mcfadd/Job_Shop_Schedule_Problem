import itertools
import operator

import pytest

from JSSP import data
from JSSP.solution.factory import SolutionFactory, TaskWrapper, _JobTaskHeap
from tests.schedule_checker import check_solution, read_fjs_instance
from tests.util import sample_fjs_instances


def test_task_wrapper_class(csv_data):
    task1 = csv_data.jobs[0].get_task(0)
    task2 = csv_data.jobs[0].get_task(1)

    max_heap_obj_task1 = TaskWrapper(csv_data, task1)
    max_heap_obj_task2 = TaskWrapper(csv_data, task2)
    assert max_heap_obj_task1 > max_heap_obj_task2


@pytest.mark.parametrize(
    'max_heap, in_order', [pytest.param(False, operator.le, id='min'), pytest.param(True, operator.ge, id='max')]
)
def test_heap(csv_data, max_heap, in_order):
    heap = _JobTaskHeap(csv_data, max_heap=max_heap)
    for job in csv_data.jobs:
        for task in job.get_tasks():
            heap.push(task)

    avg_processing_times = []
    while len(heap) > 0:
        task = heap.pop()
        task_index = csv_data.job_task_index_matrix[task.get_job_id(), task.get_task_id()]

        processing_times = [
            processing_time
            for processing_time in csv_data.task_processing_times_matrix[task_index]
            if processing_time != -1
        ]
        avg_processing_times.append(sum(processing_times) / len(processing_times))

    for popped, popped_next in itertools.pairwise(avg_processing_times):
        assert in_order(popped, popped_next)


# The factory raises InfeasibleSolutionException if it generates an infeasible solution, which fails these tests.
# The independent checker also finds what JSSP does not notice, e.g. a task on a machine that cannot run it.


def test_generate_feasible_solution(csv_data, csv_instance):
    for solution in SolutionFactory(csv_data).get_n_solutions(500):
        check_solution(csv_instance, solution)


@pytest.mark.parametrize('fjs_instance', sample_fjs_instances)
def test_generate_feasible_solution_fjs(fjs_instance):
    instance = read_fjs_instance(fjs_instance)
    for solution in SolutionFactory(data.FJSData(fjs_instance)).get_n_solutions(20):
        check_solution(instance, solution)


@pytest.mark.parametrize('fjs_instance', sample_fjs_instances)
def test_generate_feasible_solution_spt(fjs_instance):
    instance = read_fjs_instance(fjs_instance)
    for solution in SolutionFactory(data.FJSData(fjs_instance)).get_n_shortest_process_time_first_solution(50):
        check_solution(instance, solution)


@pytest.mark.parametrize('fjs_instance', sample_fjs_instances)
def test_generate_feasible_solution_lpt(fjs_instance):
    instance = read_fjs_instance(fjs_instance)
    for solution in SolutionFactory(data.FJSData(fjs_instance)).get_n_longest_process_time_first_solution(50):
        check_solution(instance, solution)


@pytest.mark.parametrize('rule', ['shortest', 'longest'])
def test_generate_feasible_solution_by_processing_time_with_setup_times(csv_data, csv_instance, rule):
    generate = getattr(SolutionFactory(csv_data), f'get_n_{rule}_process_time_first_solution')
    for solution in generate(50):
        check_solution(csv_instance, solution)
