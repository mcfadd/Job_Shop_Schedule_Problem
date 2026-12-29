from functools import partial
from pathlib import Path

from JSSP import FJSData, Solver
from tests.unit.test_tabu_search_worker_failure import with_time_limit

instance = Path(__file__).parents[2] / 'data/fjs_data/Brandimarte/Brandimarte_Mk01.fjs'


def test_list_of_the_caller_is_not_modified():
    solver = Solver(FJSData(instance))
    solution = solver.solution_factory.get_solution()
    initial_solutions = [solution]

    # the second process starts from a random solution
    with_time_limit(partial(solver.tabu_search_iter, 0, num_processes=2, initial_solutions=initial_solutions))

    assert len(initial_solutions) == 1
    assert initial_solutions[0] is solution
    assert len(solver.ts_agent_list) == 2
