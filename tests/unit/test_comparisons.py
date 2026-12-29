"""
Tasks and jobs are compared with each other and with anything else, and a Heap gives its objects by index.
"""

import pytest

from JSSP.data import Job, Task
from JSSP.util import Heap


def _make_job(job_id=0, number_of_tasks=2):
    job = Job(job_id)
    job.max_sequence = number_of_tasks - 1
    for task_id in range(number_of_tasks):
        job.tasks.append(Task(job_id, task_id, task_id, [0, 1], 5))
    return job


@pytest.mark.parametrize('thing', [Task(0, 0, 0, [0, 1], 5), _make_job()], ids=['Task', 'Job'])
@pytest.mark.parametrize('other', [None, 0, 'job 0', []], ids=repr)
def test_comparison_with_something_else(thing, other):
    assert not thing == other
    assert not other == thing
    assert thing != other
    assert thing not in [other]


def test_task_is_not_equal_to_a_job():
    assert Task(0, 0, 0, [0, 1], 5) != _make_job()


def test_tasks():
    assert Task(0, 1, 2, [0, 1], 5) == Task(0, 1, 2, [0, 1], 5)
    for other in (Task(1, 1, 2, [0, 1], 5), Task(0, 0, 2, [0, 1], 5), Task(0, 1, 0, [0, 1], 5), Task(0, 1, 2, [0], 5)):
        assert Task(0, 1, 2, [0, 1], 5) != other


def test_jobs():
    assert _make_job() == _make_job()
    assert _make_job() != _make_job(job_id=1)
    assert _make_job() != _make_job(number_of_tasks=3)


@pytest.mark.parametrize('max_heap, first', [(False, 1), (True, 3)])
def test_heap_by_index(max_heap, first):
    heap = Heap(max_heap=max_heap)
    for value in (2, 3, 1):
        heap.push(value)

    assert heap[0] == first
    assert sorted(heap[i] for i in range(len(heap))) == [1, 2, 3]
