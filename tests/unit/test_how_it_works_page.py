"""
docs/how_it_works.rst: what the page says about its example, and about what is tabu, is what the package does.

tools/check_examples.py also runs the script of the page, but does not look at what it prints.
"""

import itertools
import re
import textwrap

import numpy as np
import pytest

from JSSP import FJSData
from JSSP._rng import Rng
from JSSP.exception import InfeasibleSolutionException
from JSSP.solution import Solution, SolutionFactory
from JSSP.tabu_search._critical_path import CriticalPathSearch
from tests.util import fjs_data, project_root

path = project_root / 'docs/how_it_works.rst'
if not path.parent.exists():
    pytest.skip('the tests of a wheel run without the rest of the repository', allow_module_level=True)

# [job, task, sequence, machine] of the first schedule on the page
FIRST_SCHEDULE = [[0, 0, 0, 0], [1, 0, 0, 0], [0, 1, 1, 1], [1, 1, 1, 1]]


@pytest.fixture(scope='module')
def page():
    return path.read_text(encoding='utf-8')


@pytest.fixture(scope='module')
def script(page):
    """The names that the script of the page defines. Its main() is not run."""
    names = {'__name__': 'how_it_works'}
    exec(get_block(page, 'python'), names)
    return names


@pytest.fixture(scope='module')
def data(script):
    return script['make_data']()


def get_block(page, language):
    (block,) = re.findall(rf'^\.\. code-block:: {language}\n\n((?:[ \t]+.*\n|\n)+)', page, flags=re.MULTILINE)
    return textwrap.dedent(block).strip('\n') + '\n'


def get_makespan(data, operations):
    """:returns: makespan, None if the operations are infeasible"""
    try:
        return Solution(data, np.array(operations, dtype=np.intc)).makespan
    except InfeasibleSolutionException:
        return None


def make_search(data, seed):
    """A search from the first schedule that looks at every machine, as the script of the page does it."""
    return CriticalPathSearch(data, np.array(FIRST_SCHEDULE, dtype=np.intc), Rng(seed), 1, 20, 300, 1.0, 100)


def test_script_prints_what_the_page_shows(page, script, capsys):
    script['main']()
    assert capsys.readouterr().out == get_block(page, 'text')


def test_iterations_do_not_depend_on_the_seed(data):
    # the script has no seed, so what it prints has to be the same with every one
    for seed in range(50):
        search = make_search(data, seed)
        makespans = [search.makespan]
        for _ in range(2):
            search.run(1)
            makespans.append(search.makespan)
        assert makespans == [12, 11, 10]


def test_no_schedule_is_shorter_than_the_last_one(page, data):
    assert 'No schedule of this instance is shorter than 10 minutes.' in page
    makespans = []
    for order in itertools.permutations(FIRST_SCHEDULE):
        for machine in 0, 1:
            # only task 0 of job 1 can use both machines
            operations = [row[:3] + [machine] if row[:2] == [1, 0] else row for row in order]
            makespans.append(get_makespan(data, operations))
    assert min(makespan for makespan in makespans if makespan is not None) == 10


def test_table_of_moves(page, data):
    task_0_0, task_1_0, task_0_1, task_1_1 = FIRST_SCHEDULE
    on_machine_1 = task_1_0[:3] + [1]
    index = data.job_task_index_matrix
    values = make_search(data, seed=0).insertions_of(index[1, 0])

    # keys of values: the machine, and the operation before the new place or -1
    first_on_machine_1, after_0_1 = (1, -1), (1, index[0, 1])
    assert values.keys() == {first_on_machine_1, after_0_1}, 'the two other places of the table are feasible'
    rows = [' '.join(line.split()) for line in page.splitlines()]
    for place, key, operations in (
        ('machine 1, before ``0_1``', first_on_machine_1, [task_0_0, on_machine_1, task_0_1, task_1_1]),
        ('machine 1, before ``1_1``', after_0_1, [task_0_0, task_0_1, on_machine_1, task_1_1]),
    ):
        value, _ = values[key]
        assert f'{place} {value:.0f} {get_makespan(data, operations):.0f}' in rows

    assert 'machine 0, before ``0_0`` forbidden pair' in rows
    assert data.get_setup_time(0, 0, 1, 0) == -1
    assert 'machine 1, after ``1_1`` circle, ``1_1`` waits for ``1_0``' in rows


def test_other_operations_of_the_path_have_no_better_place(page, data):
    assert 'The other two operations of the path have no better place.' in ' '.join(page.split())
    search = make_search(data, seed=0)
    for job, task in (0, 0), (1, 1):
        moves = search.insertions_of(data.job_task_index_matrix[job, task])
        assert all(value > 11 for value, _ in moves.values())


@pytest.mark.parametrize('tabu_list_size', [5, 20])
def test_operation_that_left_a_machine_does_not_come_back_while_it_is_tabu(tabu_list_size):
    """
    The section "What Is Tabu". Moves within a machine are not looked at, because one that swaps two neighbors can be
    the move of either. With this instance and seed the search always finds a move that is not tabu.
    """
    mk06 = FJSData(fjs_data / 'Brandimarte' / 'Brandimarte_Mk06.fjs')
    initial_solution = SolutionFactory(mk06, seed=1).get_solution()
    search = CriticalPathSearch(mk06, initial_solution.operation_2d_array, Rng(1), 1, tabu_list_size, 300, 1.0, 0)

    def get_machines():
        return {op: machine for machine, ops in enumerate(search.machine_sequences()) for op in ops}

    left_at = {}  # (operation, machine) -> last iteration that took it from there
    iterations_until_return = []
    for iteration in range(1000):
        best_makespan, before = search.best_makespan, get_machines()
        search.run(1)
        after = get_machines()
        for op in before:
            if after[op] != before[op]:
                # a move that is expected to give a new best solution is allowed although it is tabu
                is_exception = search.best_makespan < best_makespan
                if (op, after[op]) in left_at and not is_exception:
                    iterations_until_return.append(iteration - left_at[op, after[op]])
                left_at[op, before[op]] = iteration

    # tabu in the next tabu_list_size iterations, allowed in the one after them
    assert min(iterations_until_return) == tabu_list_size + 1
