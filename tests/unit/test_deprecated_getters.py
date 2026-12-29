"""
Tests the old getters of Task and Job, which were replaced by properties, and what happens to subclasses that override them.
"""

import inspect
import pickle
import pydoc
import re
import warnings
from unittest.mock import Mock

import pytest

from JSSP import FJSData, SolutionFactory
from JSSP.data import Job, Task
from tests.util import fjs_data

TASK_VALUES = {
    'job_id': 3,
    'task_id': 1,
    'sequence': 2,
    'usable_machines': [4, 0],
    'pieces': -1,
    'processing_times': [7.5, 9],
}
JOB_VALUES = {'job_id': 3, 'tasks': ['a', 'b'], 'number_of_tasks': 2, 'max_sequence': 1}


def make_task(cls=Task):
    return cls(**TASK_VALUES)


def make_job(cls=Job):
    job = cls(JOB_VALUES['job_id'])
    job.tasks.extend(JOB_VALUES['tasks'])
    job.max_sequence = JOB_VALUES['max_sequence']
    return job


PROPERTIES = [
    *[pytest.param(make_task, name, value, id=f'Task.{name}') for name, value in TASK_VALUES.items()],
    *[pytest.param(make_job, name, value, id=f'Job.{name}') for name, value in JOB_VALUES.items()],
]


# no release had a getter for this one
WITH_OLD_GETTER = [case for case in PROPERTIES if case.id != 'Task.processing_times']


@pytest.mark.parametrize('make, name, value', WITH_OLD_GETTER)
def test_old_getter_works_and_names_the_property(make, name, value):
    instance = make()
    class_name = type(instance).__name__

    with pytest.warns(DeprecationWarning) as record:
        old_value = getattr(instance, f'get_{name}')()

    assert old_value == getattr(instance, name) == value
    assert [str(warning.message) for warning in record] == [
        f'{class_name}.get_{name}() is deprecated, use the property {name}'
    ]
    # the warning is about the line that calls the getter
    assert record[0].filename == __file__


@pytest.mark.parametrize('make, name, value', WITH_OLD_GETTER)
def test_old_getter_is_documented(make, name, value):
    cls = type(make())
    getter = getattr(cls, f'get_{name}')

    # that includes the type of the value
    assert inspect.signature(getter) == inspect.signature(getattr(cls, name).fget)
    assert inspect.signature(getter).return_annotation is not inspect.Signature.empty
    assert getter.__doc__ == f'Deprecated, use the property {name}.'
    assert f'get_{name}(self)' in pydoc.plain(pydoc.render_doc(cls))
    assert getattr(cls, name).__doc__


def test_old_setter_works_and_names_the_property():
    job = make_job()

    with pytest.warns(DeprecationWarning) as record:
        job.set_max_sequence(5)

    assert job.max_sequence == 5
    assert [str(warning.message) for warning in record] == [
        'Job.set_max_sequence() is deprecated, assign to the property max_sequence'
    ]
    assert record[0].filename == __file__


@pytest.mark.parametrize('make, name, value', [case for case in PROPERTIES if case.id != 'Job.max_sequence'])
def test_properties_are_read_only(make, name, value):
    instance = make()

    with pytest.raises(AttributeError):
        setattr(instance, name, value)


def test_pickles_have_the_names_of_older_versions():
    # an object that was pickled by an older version can only be loaded if these names stay
    assert vars(make_task()) == {f'_{name}': value for name, value in TASK_VALUES.items()}
    assert vars(make_job()) == {'_job_id': 3, '_tasks': ['a', 'b'], '_max_sequence': 1}

    assert pickle.loads(pickle.dumps(make_task())) == make_task()
    assert pickle.loads(pickle.dumps(make_job())) == make_job()


def define_task_with_old_override():
    with pytest.warns(DeprecationWarning) as record:

        class OneMachineTask(Task):
            def get_usable_machines(self):
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore', DeprecationWarning)
                    return super().get_usable_machines()[:1]

    assert [str(warning.message) for warning in record] == [
        f'{OneMachineTask.__qualname__} overrides get_usable_machines(), which is deprecated, '
        'override the property usable_machines'
    ]
    assert record[0].filename == __file__
    return OneMachineTask


def test_subclass_that_overrides_an_old_getter():
    task = make_task(define_task_with_old_override())

    assert task.usable_machines == [4]
    assert task.get_usable_machines() == [4]
    # the others are not affected
    assert task.sequence == 2
    assert make_task().usable_machines == [4, 0]


def test_subclass_of_a_subclass_that_overrides_an_old_getter():
    parent = define_task_with_old_override()

    with pytest.warns(DeprecationWarning, match='overrides get_usable_machines'):

        class Reversed(parent):
            def get_usable_machines(self):
                return [*super().get_usable_machines(), 8]

    assert make_task(Reversed).usable_machines == [4, 8]
    assert make_task(Reversed).get_usable_machines() == [4, 8]


def test_mixin_that_overrides_an_old_getter():
    class Later:
        def get_sequence(self):
            return self._sequence + 1

    with pytest.warns(DeprecationWarning, match='LaterTask overrides get_sequence') as record:

        class LaterTask(Later, Task):
            pass

    assert record[0].filename == __file__
    assert make_task(LaterTask).sequence == make_task(LaterTask).get_sequence() == 3

    # neither a subclass that overrides nothing nor a mock in the class gives another warning
    with warnings.catch_warnings():
        warnings.simplefilter('error')

        class WithMock(LaterTask):
            logger = Mock()

        class Subclass(WithMock):
            pass

    assert make_task(Subclass).sequence == 3


def test_search_uses_an_overridden_old_getter():
    data = FJSData(fjs_data / 'Brandimarte' / 'Brandimarte_Mk01.fjs')
    cls = define_task_with_old_override()
    for job in data.jobs:
        job.tasks[:] = [
            cls(task.job_id, task.task_id, task.sequence, task.usable_machines, task.pieces) for task in job.tasks
        ]
    assert any(len(Task.usable_machines.fget(task)) > 1 for job in data.jobs for task in job.tasks)

    solution = SolutionFactory(data).get_solution()

    for job_id, task_id, _, machine in solution.operation_2d_array:
        assert data.get_job(job_id).get_task(task_id).usable_machines == [machine]


def test_overriding_an_old_getter_keeps_the_setter():
    with pytest.warns(DeprecationWarning, match='overrides get_max_sequence'):

        class CustomJob(Job):
            def get_max_sequence(self):
                return self._max_sequence + 10

    job = make_job(CustomJob)
    assert job.max_sequence == 11
    job.max_sequence = 2
    assert job.max_sequence == 12


def test_subclass_that_overrides_the_property():
    class LaterTask(Task):
        @property
        def sequence(self):
            return super().sequence + 1

    task = make_task(LaterTask)
    assert task.sequence == 3
    with pytest.warns(DeprecationWarning, match=re.escape('Task.get_sequence() is deprecated')):
        assert task.get_sequence() == 3


def test_subclass_that_overrides_both():
    class CompatibleTask(Task):
        @property
        def sequence(self):
            return 7

        def get_sequence(self):
            return self.sequence

    assert make_task(CompatibleTask).sequence == 7
    assert make_task(CompatibleTask).get_sequence() == 7
