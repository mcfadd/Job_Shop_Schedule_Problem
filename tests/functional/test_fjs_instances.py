import pytest

from JSSP import data
from JSSP.solver import Solver
from tests.schedule_checker import check_excel_file, check_genetic_algorithm, check_tabu_search, read_fjs_instance
from tests.util import sample_fjs_instances

ts_parameters = {
    'num_solutions_per_process': 1,
    'num_processes': 1,
    'tabu_list_size': 10,
    'neighborhood_size': 25,
    'neighborhood_wait': 0.1,
    'probability_change_machine': 0.8,
}

ga_parameters = {
    'iterations': 10,  # keep this value small
    'population_size': 50,  # keep this value small
    'mutation_probability': 0.8,
    'selection_size': 5,
}


def _assert_evolved(solver, benchmark):
    assert solver.solution is not None
    assert solver.ga_agent is not None

    # test parameters were set
    assert not solver.ga_agent.time_condition
    assert solver.ga_agent.benchmark == benchmark
    for name, value in ga_parameters.items():
        assert getattr(solver.ga_agent, name) == value, name

    assert len(solver.ga_agent.initial_population) == ga_parameters['population_size']
    assert len(solver.ga_agent.result_population) == ga_parameters['population_size']

    # test that the result solution is better than all the solutions in the initial population
    for initial_sol in solver.ga_agent.initial_population:
        assert solver.solution <= initial_sol

    # test that the result population does not have duplicate solutions
    seen = []
    assert not any(sol in seen or seen.append(sol) for sol in solver.ga_agent.result_population)


@pytest.mark.parametrize('fjs_instance', sample_fjs_instances)
def test_ts_iter(fjs_instance, tmp_path):
    solver = Solver(data.FJSData(fjs_instance))
    solver.tabu_search_iter(50, **ts_parameters)  # keep the number of iterations small

    assert solver.solution is not None
    instance = read_fjs_instance(fjs_instance)
    check_tabu_search(instance, solver)

    # output results
    output_file = tmp_path / 'fjs_ts_schedule.xlsx'
    solver.solution.create_schedule_xlsx_file(output_file)
    assert output_file.exists()
    check_excel_file(instance, solver.solution, output_file)


@pytest.mark.parametrize('fjs_instance', sample_fjs_instances)
def test_ts_iter_benchmark(fjs_instance, tmp_path):
    solver = Solver(data.FJSData(fjs_instance))
    solver.tabu_search_iter(50, **ts_parameters, benchmark=True)  # keep the number of iterations small

    assert solver.solution is not None
    instance = read_fjs_instance(fjs_instance)
    check_tabu_search(instance, solver)

    # output results
    output_dir = tmp_path / 'fjs_ts_benchmark'
    solver.output_benchmark_results(output_dir, auto_open=False)
    assert output_dir.exists()
    check_excel_file(instance, solver.solution, output_dir / 'ts_schedule.xlsx', continuous=True)


@pytest.mark.parametrize('fjs_instance', sample_fjs_instances)
def test_ga_iter(fjs_instance, tmp_path):
    solver = Solver(data.FJSData(fjs_instance))
    solver.genetic_algorithm_iter(**ga_parameters)

    _assert_evolved(solver, benchmark=False)
    instance = read_fjs_instance(fjs_instance)
    check_genetic_algorithm(instance, solver)

    # output results
    output_file = tmp_path / 'fjs_ga_schedule.xlsx'
    solver.solution.create_schedule_xlsx_file(output_file)
    assert output_file.exists()
    check_excel_file(instance, solver.solution, output_file)


@pytest.mark.parametrize('fjs_instance', sample_fjs_instances)
def test_ga_iter_benchmark(fjs_instance, tmp_path):
    solver = Solver(data.FJSData(fjs_instance))
    solver.genetic_algorithm_iter(**ga_parameters, benchmark=True)

    _assert_evolved(solver, benchmark=True)
    instance = read_fjs_instance(fjs_instance)
    check_genetic_algorithm(instance, solver)

    # output results
    output_dir = tmp_path / 'fjs_ga_benchmark'
    solver.output_benchmark_results(output_dir, auto_open=False)
    assert output_dir.exists()
    check_excel_file(instance, solver.solution, output_dir / 'ga_schedule.xlsx', continuous=True)
