import pytest

from JSSP.solver import Solver
from tests.schedule_checker import check_excel_file, check_tabu_search

parameters = {
    'tabu_list_size': 50,
    'neighborhood_size': 200,
    'neighborhood_wait': 0.1,
    'probability_change_machine': 0.8,
}


def _assert_searched(solver, limit_name, limit, num_processes, num_solutions_per_process, benchmark):
    assert solver.solution is not None
    assert solver.ts_agent_list is not None

    # test parameters were set
    assert len(solver.ts_agent_list) == num_processes
    for ts_agent in solver.ts_agent_list:
        assert getattr(ts_agent, limit_name) == limit
        assert ts_agent.time_condition == (limit_name == 'runtime')
        assert ts_agent.benchmark == benchmark
        assert ts_agent.num_solutions_to_find == num_solutions_per_process
        for name, value in parameters.items():
            assert getattr(ts_agent, name) == value, name


# runtime is in seconds
limits = pytest.mark.parametrize('limit_name, limit', [('runtime', 5), ('iterations', 50)])


def _search(solver, limit_name, limit, **kwargs):
    search = solver.tabu_search_time if limit_name == 'runtime' else solver.tabu_search_iter
    search(limit, num_solutions_per_process=1, num_processes=2, **parameters, **kwargs)


@limits
def test_ts(csv_data, csv_instance, tmp_path, limit_name, limit):
    solver = Solver(csv_data)
    _search(solver, limit_name, limit)

    _assert_searched(solver, limit_name, limit, num_processes=2, num_solutions_per_process=1, benchmark=False)
    check_tabu_search(csv_instance, solver)

    # output results
    output_file = tmp_path / 'ts_test_schedule.xlsx'
    solver.solution.create_schedule_xlsx_file(output_file)
    assert output_file.exists()
    check_excel_file(csv_instance, solver.solution, output_file)


@limits
def test_ts_benchmark(csv_data, csv_instance, tmp_path, limit_name, limit):
    solver = Solver(csv_data)
    _search(solver, limit_name, limit, benchmark=True)

    _assert_searched(solver, limit_name, limit, num_processes=2, num_solutions_per_process=1, benchmark=True)
    check_tabu_search(csv_instance, solver)

    # test benchmark results were produced
    for ts_agent in solver.ts_agent_list:
        assert ts_agent.benchmark_iterations != 0
        assert len(ts_agent.neighborhood_size_v_iter) != 0
        assert len(ts_agent.seed_solution_makespan_v_iter) != 0
        assert len(ts_agent.tabu_size_v_iter) != 0
        assert ts_agent.min_makespan_coordinates != (0, 0)

    # output results
    output_dir = tmp_path / 'ts_test_benchmark'
    solver.output_benchmark_results(output_dir, auto_open=False)
    assert output_dir.exists()
    check_excel_file(csv_instance, solver.solution, output_dir / 'ts_schedule.xlsx', continuous=True)


@pytest.mark.parametrize('num_processes', [1, 2, 3, 4])
@pytest.mark.parametrize('num_solutions_per_process', [1, 2, 3, 4, 5])
def test_ts_multiple_solutions_per_process(csv_data, csv_instance, num_processes, num_solutions_per_process):
    iterations = 10

    solver = Solver(csv_data)
    solver.tabu_search_iter(
        iterations, num_solutions_per_process=num_solutions_per_process, num_processes=num_processes, **parameters
    )

    _assert_searched(solver, 'iterations', iterations, num_processes, num_solutions_per_process, benchmark=False)
    check_tabu_search(csv_instance, solver)

    all_solutions = []
    for ts_agent in solver.ts_agent_list:
        all_solutions += ts_agent.all_solutions

    assert len(all_solutions) == num_processes * num_solutions_per_process
