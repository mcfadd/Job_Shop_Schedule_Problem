"""
Tests that errors are raised as exceptions that say what is wrong, and that code which catches what older versions raised
still works.
"""

import pickle

import pytest

from JSSP import Solver, SpreadsheetData, benchmark_plotter
from JSSP.exception import InfeasibleSolutionException, NoBenchmarkResultsException, UnsupportedFileTypeException
from JSSP.genetic_algorithm import GeneticAlgorithmAgent
from JSSP.solution import Solution
from JSSP.tabu_search import TabuSearchAgent
from tests.util import setup_times_example


@pytest.mark.parametrize('to_input', [lambda path: path, str], ids=['path', 'str'])
@pytest.mark.parametrize('parameter', ['seq_dep_matrix', 'machine_speeds', 'job_tasks'])
def test_unsupported_file_type(tmp_path, parameter, to_input):
    files = {
        'seq_dep_matrix': setup_times_example / 'sequenceDependencyMatrix.csv',
        'machine_speeds': setup_times_example / 'machineRunSpeed.csv',
        'job_tasks': setup_times_example / 'jobTasks.csv',
    }
    path = tmp_path / 'table.txt'
    path.write_text(files[parameter].read_text())
    files[parameter] = to_input(path)

    with pytest.raises(UnsupportedFileTypeException) as exc_info:
        SpreadsheetData(**files)

    assert str(exc_info.value) == f'{parameter} is {path}, expected a .csv or .xlsx file, or a DataFrame'


@pytest.mark.parametrize(
    'exception, bases',
    [
        (UnsupportedFileTypeException, (UserWarning, ValueError)),
        (NoBenchmarkResultsException, (UserWarning, RuntimeError)),
    ],
)
def test_older_code_that_catches_user_warnings_still_works(exception, bases):
    for base in bases:
        with pytest.raises(base):
            raise exception('message')


@pytest.fixture
def make_solver(csv_data, csv_data_solution_factory):
    """
    Returns a function that makes a Solver whose algorithms ran with benchmark=True or False, or did not run (None).
    """

    def make(ts_benchmark, ga_benchmark):
        solver = Solver(csv_data)
        if ts_benchmark is not None:
            solver.ts_agent_list = [
                TabuSearchAgent(
                    1,
                    False,
                    csv_data_solution_factory.get_solution(),
                    neighborhood_size=5,
                    neighborhood_wait=1,
                    benchmark=ts_benchmark,
                )
            ]
            solver.ts_agent_list[0].start()
        if ga_benchmark is not None:
            population = csv_data_solution_factory.get_n_solutions(4)
            solver.ga_agent = GeneticAlgorithmAgent(1, population, benchmark=ga_benchmark)
            solver.ga_agent.start()
        return solver

    return make


@pytest.fixture
def shown(monkeypatch):
    """
    List of the figures that iplot_benchmark_results shows.
    """
    figures = []
    monkeypatch.setattr(benchmark_plotter, 'iplot', figures.append)
    return figures


NOT_FINISHED = 'has not finished a run'
WITHOUT_BENCHMARK = 'ran with benchmark=False'


def check_nothing_to_show(solver, tmp_path, shown, ts_reason, ga_reason):
    message = (
        f'There are no benchmark results to show: tabu search {ts_reason}, the genetic algorithm {ga_reason}. '
        'Run one of them with benchmark=True first.'
    )
    with pytest.raises(NoBenchmarkResultsException) as exc_info:
        solver.output_benchmark_results(tmp_path / 'report', auto_open=False)
    assert str(exc_info.value) == message
    assert not (tmp_path / 'report').exists()

    with pytest.raises(NoBenchmarkResultsException) as exc_info:
        solver.iplot_benchmark_results()
    assert str(exc_info.value) == message
    assert shown == []


@pytest.mark.parametrize(
    'ts_benchmark, ga_benchmark, ts_reason, ga_reason',
    [
        pytest.param(None, None, NOT_FINISHED, NOT_FINISHED, id='no_run'),
        pytest.param(False, None, WITHOUT_BENCHMARK, NOT_FINISHED, id='only_ts'),
        pytest.param(None, False, NOT_FINISHED, WITHOUT_BENCHMARK, id='only_ga'),
        pytest.param(False, False, WITHOUT_BENCHMARK, WITHOUT_BENCHMARK, id='both'),
    ],
)
def test_nothing_to_show(make_solver, tmp_path, shown, ts_benchmark, ga_benchmark, ts_reason, ga_reason):
    solver = make_solver(ts_benchmark, ga_benchmark)

    check_nothing_to_show(solver, tmp_path, shown, ts_reason, ga_reason)


def test_nothing_to_show_with_an_empty_list_of_agents(shown):
    with pytest.raises(NoBenchmarkResultsException):
        benchmark_plotter.iplot_benchmark_results(ts_agent_list=[])


def interrupt_genetic_algorithm(solver):
    def interrupt(population, selection_size):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        solver.genetic_algorithm_iter(1, population_size=12, selection_method_enum=interrupt, benchmark=True)


def test_nothing_to_show_after_an_interrupted_run(make_solver, tmp_path, shown):
    solver = make_solver(None, None)
    interrupt_genetic_algorithm(solver)

    check_nothing_to_show(solver, tmp_path, shown, NOT_FINISHED, NOT_FINISHED)


@pytest.mark.parametrize('ga_is_interrupted', [False, True])
def test_results_of_one_algorithm_are_shown(make_solver, tmp_path, shown, ga_is_interrupted):
    solver = make_solver(True, False)
    if ga_is_interrupted:
        interrupt_genetic_algorithm(solver)

    solver.output_benchmark_results(tmp_path, auto_open=False)
    solver.iplot_benchmark_results()

    assert sorted(path.stem for path in tmp_path.iterdir()) == [
        'index',
        'neighborhood_sizes',
        'tabu_list_sizes',
        'ts_gantt_chart',
        'ts_makespans',
        'ts_schedule',
    ]
    assert len(shown) == 4


@pytest.mark.parametrize('selection_size', [None, 1, 0, -3])
def test_selection_size_that_is_too_small(csv_data_solution_factory, selection_size):
    population = csv_data_solution_factory.get_n_solutions(4)

    with pytest.raises(ValueError, match=f'selection_size is {selection_size}, expected an integer greater than 1'):
        GeneticAlgorithmAgent(1, population, selection_size=selection_size)


def test_infeasible_solution_has_a_message(csv_data, infeasible_operations):
    with pytest.raises(InfeasibleSolutionException, match='before one of its job with a lower sequence number') as info:
        Solution(csv_data, infeasible_operations)

    assert str(pickle.loads(pickle.dumps(info.value))) == str(info.value)
    assert str(InfeasibleSolutionException('another message')) == 'another message'
