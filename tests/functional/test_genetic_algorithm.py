import pytest

from JSSP.genetic_algorithm import GASelectionEnum
from JSSP.solver import Solver
from tests.schedule_checker import check_excel_file, check_genetic_algorithm

parameters = {
    'population_size': 100,
    'mutation_probability': 0.8,
}

# runtime is in seconds
limits = pytest.mark.parametrize('limit_name, limit', [('runtime', 5), ('iterations', 50)])


def _evolve(solver, limit_name, limit, **kwargs):
    evolve = solver.genetic_algorithm_time if limit_name == 'runtime' else solver.genetic_algorithm_iter
    evolve(**{limit_name: limit}, population=None, **parameters, **kwargs)


def _assert_evolved(solver, limit_name, limit, benchmark):
    assert solver.solution is not None
    assert solver.ga_agent is not None

    # test parameters were set
    assert getattr(solver.ga_agent, limit_name) == limit
    assert solver.ga_agent.time_condition == (limit_name == 'runtime')
    assert solver.ga_agent.benchmark == benchmark
    for name, value in parameters.items():
        assert getattr(solver.ga_agent, name) == value, name

    assert len(solver.ga_agent.initial_population) != 0
    assert len(solver.ga_agent.result_population) != 0
    assert len(solver.ga_agent.initial_population) == len(solver.ga_agent.result_population)

    # test that the result solution is better than all the solutions in the initial population
    for initial_sol in solver.ga_agent.initial_population:
        assert solver.solution <= initial_sol


@limits
def test_ga(csv_data, csv_instance, tmp_path, limit_name, limit):
    solver = Solver(csv_data)
    _evolve(solver, limit_name, limit, selection_size=5)

    _assert_evolved(solver, limit_name, limit, benchmark=False)
    check_genetic_algorithm(csv_instance, solver)
    assert solver.ga_agent.selection_size == 5

    # output results
    output_file = tmp_path / 'ga_test_schedule.xlsx'
    solver.solution.create_schedule_xlsx_file(output_file)
    assert output_file.exists()
    check_excel_file(csv_instance, solver.solution, output_file)


@limits
def test_ga_benchmark(csv_data, csv_instance, tmp_path, limit_name, limit):
    solver = Solver(csv_data)
    _evolve(solver, limit_name, limit, selection_size=5, benchmark=True)

    _assert_evolved(solver, limit_name, limit, benchmark=True)
    check_genetic_algorithm(csv_instance, solver)
    assert solver.ga_agent.selection_size == 5

    # test benchmark results were produced
    assert len(solver.ga_agent.best_solution_makespan_v_iter) != 0
    assert len(solver.ga_agent.avg_population_makespan_v_iter) != 0
    assert len(solver.ga_agent.min_makespan_coordinates) != 0

    # output results
    output_dir = tmp_path / 'ga_test_benchmark'
    solver.output_benchmark_results(output_dir, auto_open=False)
    assert output_dir.exists()
    check_excel_file(csv_instance, solver.solution, output_dir / 'ga_schedule.xlsx', continuous=True)


@pytest.mark.parametrize(
    'selection_method, selection_size',
    [
        pytest.param(GASelectionEnum.TOURNAMENT, 5, id='tournament'),
        pytest.param(GASelectionEnum.FITNESS_PROPORTIONATE, 2, id='fitness_proportionate'),
        pytest.param(GASelectionEnum.RANDOM, 2, id='random'),
    ],
)
def test_ga_selection_methods(csv_data, csv_instance, selection_method, selection_size):
    solver = Solver(csv_data)
    _evolve(solver, 'iterations', 50, selection_method_enum=selection_method, selection_size=selection_size)

    _assert_evolved(solver, 'iterations', 50, benchmark=False)
    check_genetic_algorithm(csv_instance, solver)
    assert solver.ga_agent.selection_method == selection_method

    # test that the result population does not have duplicate solutions
    seen = []
    assert not any(sol in seen or seen.append(sol) for sol in solver.ga_agent.result_population)
