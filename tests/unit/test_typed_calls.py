"""
The calls that a user of JSSP writes, with annotations. mypy checks this file together with the package, in strict mode
(see [tool.mypy] in pyproject.toml).

If a parameter has a type that is too narrow, mypy finds nothing wrong in the package, only in the code of a user who
passes something else that works. So a call that has to be possible belongs here. pytest runs the calls too, because an
annotation that accepts what does not work is no better. What the calls return is tested in the other files.

Do not import pytest or a module of the tests here: mypy would check that module as well, and CI does not install pytest
for mypy.
"""

import datetime
import functools
import multiprocessing.queues
import pickle
import warnings
from pathlib import Path
from typing import assert_type

import numpy as np
import pandas as pd

from JSSP import FJSData, SolutionFactory, Solver, SpreadsheetData
from JSSP.data import Data
from JSSP.genetic_algorithm import GASelectionEnum, GeneticAlgorithmAgent
from JSSP.solution import Solution
from JSSP.tabu_search import TabuSearchAgent

DATA = Path(__file__).parents[2] / 'data'
MK01 = DATA / 'fjs_data/Brandimarte/Brandimarte_Mk01.fjs'
CSV_FILES = (
    DATA / 'setup_times_example/sequenceDependencyMatrix.csv',
    DATA / 'setup_times_example/machineRunSpeed.csv',
    DATA / 'setup_times_example/jobTasks.csv',
)


def select_last(population: list[Solution], selection_size: int) -> Solution:
    return population.pop()


class SelectFirst:
    def __call__(self, population: list[Solution], selection_size: int) -> Solution:
        return population.pop(0)


def select_from_three(population: list[Solution], selection_size: int) -> Solution:
    return GASelectionEnum.TOURNAMENT(population, 3)


def test_data(tmp_path: Path) -> None:
    setup_times, machine_speeds, job_tasks = CSV_FILES
    instances: list[Data] = [
        FJSData(MK01),
        FJSData(str(MK01)),
        SpreadsheetData(setup_times, machine_speeds, job_tasks),
        SpreadsheetData(None, str(machine_speeds), str(job_tasks)),
        SpreadsheetData(None, pd.read_csv(machine_speeds), pd.read_csv(job_tasks)),
    ]
    Data.convert_fjs_to_csv(MK01, tmp_path)
    Data.convert_fjs_to_csv(str(MK01), str(tmp_path / 'folder'))

    for data in instances:
        task = data.jobs[0].tasks[0]
        # the ids can come from the package or from a matrix, where they are numpy integers
        data.get_runtime(task.job_id, task.task_id, task.usable_machines[0])
        data.get_setup_time(0, 0, *np.argwhere(data.job_task_index_matrix >= 0)[1])
        print(data, data.total_number_of_tasks + 1, data.task_processing_times_matrix.max())


def test_solutions(tmp_path: Path) -> None:
    data = FJSData(MK01)
    factory = SolutionFactory(data)
    solutions = [
        factory.get_solution(),
        factory.get_longest_process_time_first_solution(),
        *factory.get_n_solutions(2),
        *factory.get_n_shortest_process_time_first_solution(2),
    ]
    best = min(solutions)
    assert_type(best, Solution)
    same = Solution(data, best.operation_2d_array.copy())
    assert same == best and len({same, best}) == 1 and best <= sorted(solutions)[-1]
    print(best, round(best.makespan), max(best.machine_makespans))

    today = datetime.date.today()
    morning, evening = datetime.time(hour=6), datetime.time(hour=22)
    best.create_schedule_xlsx_file(tmp_path / 'schedule.xlsx', start_date=today, start_time=morning, end_time=evening)
    best.create_schedule_xlsx_file(str(tmp_path / 'schedule'), continuous=True)
    best.create_gantt_chart_html_file(
        tmp_path / 'chart.html', title='Schedule', auto_open=False, include_plotlyjs='cdn', highlight_jobs=[0, 1]
    )
    figure = best.create_gantt_chart_figure(highlight_jobs=np.unique(best.operation_2d_array[:, 0])[:2])
    figure.update_layout(font_size=16)
    for operation in best.get_operation_list_for_machine(continuous=True):
        assert operation.setup_start_time <= operation.runtime_end_time


def test_seeds() -> None:
    data = FJSData(MK01)
    numpy_integers = np.random.SeedSequence(1).generate_state(4)
    SolutionFactory(data, seed=None)
    SolutionFactory(data, seed=1)
    SolutionFactory(data, seed=numpy_integers[0])
    SolutionFactory(data, seed=np.random.SeedSequence(1))

    solver = Solver(data)
    solver.genetic_algorithm_iter(1, population_size=4, seed=None)
    solver.genetic_algorithm_iter(1, population_size=4, seed=1)
    solver.genetic_algorithm_iter(1, population_size=4, seed=numpy_integers[0])
    solver.genetic_algorithm_iter(1, population_size=4, seed=[1, 2])
    solver.genetic_algorithm_iter(1, population_size=4, seed=(1, 2))
    solver.genetic_algorithm_iter(1, population_size=4, seed=list(numpy_integers))
    solver.genetic_algorithm_iter(1, population_size=4, seed=np.array([1, 2]))
    solver.genetic_algorithm_iter(1, population_size=4, seed=np.random.SeedSequence(1))
    # repeats the last search
    solver.genetic_algorithm_iter(1, population_size=4, seed=solver.seed)


def test_genetic_algorithm() -> None:
    solver = Solver(FJSData(MK01))
    solution = solver.genetic_algorithm_iter(2)
    assert_type(solution, Solution)

    solver.genetic_algorithm_time(0, population_size=4)
    solver.genetic_algorithm_time(0.01, population_size=4, progress_bar=True, seed=1)
    solver.genetic_algorithm_time(datetime.timedelta(seconds=0.01), population_size=4)

    population = solver.solution_factory.get_n_solutions(6)
    solver.genetic_algorithm_time(
        np.float32(0.01),
        population=population,
        population_size=np.int64(4),
        selection_method_enum=select_last,
        mutation_probability=np.float32(0.5),
        selection_size=np.int64(2),
        progress_bar=True,
        seed=np.array([1, 2]),
    )
    solver.genetic_algorithm_iter(
        iterations=2,
        population=population,
        population_size=8,
        selection_method_enum=GASelectionEnum.TOURNAMENT,
        mutation_probability=0.5,
        selection_size=2,
        benchmark=True,
        verbose=True,
        seed=1,
    )
    solver.genetic_algorithm_iter(1, population, selection_method_enum=GASelectionEnum.FITNESS_PROPORTIONATE)
    for size in np.arange(2, 4):
        solver.genetic_algorithm_iter(
            size, population_size=2 * size, selection_size=size, mutation_probability=np.float32(0.5)
        )

    solver.genetic_algorithm_iter(1, population, selection_method_enum=select_last)
    solver.genetic_algorithm_iter(1, population, selection_method_enum=select_from_three)
    solver.genetic_algorithm_iter(1, population, selection_method_enum=SelectFirst())
    solver.genetic_algorithm_iter(1, population, selection_method_enum=functools.partial(select_last))
    solver.genetic_algorithm_iter(1, population, selection_method_enum=lambda solutions, size: solutions.pop())


def test_tabu_search() -> None:
    solver = Solver(FJSData(MK01))
    initial_solutions = solver.solution_factory.get_n_solutions(1)
    # Every call starts a process, so there are only two of them. mypy checks all types that an item of the list can have.
    runtimes: list[float | np.float32 | datetime.timedelta] = [datetime.timedelta(seconds=0.1)]
    solution = solver.tabu_search_time(
        runtimes[0],
        num_solutions_per_process=np.int64(2),
        num_processes=np.int64(1),
        tabu_list_size=np.int64(10),
        neighborhood_size=np.int64(100),
        probability_change_machine=np.float32(0.5),
        reset_threshold=np.int64(50),
        initial_solutions=initial_solutions,
        progress_bar=True,
        seed=np.array([1, 2]),
    )
    assert_type(solution, Solution)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        # neighborhood_wait is deprecated, but passing it is a warning and not a type error
        solver.tabu_search_iter(
            iterations=np.int64(10),
            num_solutions_per_process=np.int64(2),
            num_processes=np.int64(1),
            tabu_list_size=np.int64(10),
            neighborhood_size=np.int64(100),
            neighborhood_wait=np.float32(0.1),
            probability_change_machine=np.float32(0.5),
            reset_threshold=np.int64(50),
            initial_solutions=None,
            benchmark=True,
            verbose=True,
            seed=[1, 2],
        )
    assert any(issubclass(warning.category, DeprecationWarning) for warning in caught)

    assert solver.solution is not None and solver.ts_agent_list is not None
    print(solver.solution.makespan)
    for ts_agent in solver.ts_agent_list:
        iteration, makespan = ts_agent.min_makespan_coordinates
        assert iteration < ts_agent.benchmark_iterations and makespan == ts_agent.all_solutions[0].makespan
        print(ts_agent.seed_solution_makespan_v_iter.mean(), ts_agent.neighborhood_size_v_iter[-1])


def test_agents() -> None:
    initial_solution, *population = SolutionFactory(FJSData(MK01)).get_n_solutions(5)
    queue: multiprocessing.queues.Queue[bytes] = multiprocessing.Queue()
    ts_agent = TabuSearchAgent(
        5, False, initial_solution, num_solutions_to_find=3, neighborhood_size=50, benchmark=True, seed=1
    )
    assert_type(ts_agent.start(queue), Solution)
    assert pickle.loads(queue.get(timeout=60)).all_solutions == ts_agent.all_solutions
    TabuSearchAgent(0.01, True, initial_solution).start()

    ga_agent = GeneticAlgorithmAgent(2, population, selection_method_enum=select_last, benchmark=True, seed=1)
    assert_type(ga_agent.start(), Solution)
    ga_agent.start(callback=lambda: None)
    assert ga_agent.best_solution is not None
    assert ga_agent.min_makespan_coordinates[1] == ga_agent.best_solution_makespan_v_iter[-1]
    GeneticAlgorithmAgent(datetime.timedelta(seconds=0.01).total_seconds(), population, time_condition=True).start()


def test_benchmark_output(tmp_path: Path) -> None:
    solver = Solver(FJSData(MK01))
    solver.genetic_algorithm_iter(1, population_size=4, benchmark=True)
    solver.output_benchmark_results(tmp_path, title='Mk01', auto_open=False, include_plotlyjs='cdn')
    solver.output_benchmark_results(str(tmp_path), auto_open=False, include_plotlyjs='directory')
    solver.output_benchmark_results(output_dir=tmp_path / 'folder', title=None, auto_open=False, include_plotlyjs=True)


def not_run_because_it_needs_a_notebook(solver: Solver, solution: Solution) -> None:
    solver.iplot_benchmark_results()
    solution.iplot_gantt_chart(title='Schedule', continuous=True, highlight_jobs={0})


def not_run_because_these_are_mistakes(solver: Solver, solution: Solution) -> None:
    """
    mypy also reports a comment "type: ignore" that nothing is wrong with. So if JSSP or a parameter lost its type, and
    everything was accepted, that would be an error here.
    """
    Solver('instance.fjs')  # type: ignore[arg-type]
    solver.tabu_search_iter('100')  # type: ignore[arg-type]
    solver.tabu_search_time(1, initial_solutions=solution)  # type: ignore[arg-type]
    solver.tabu_search_time(1, tabu_size=10)  # type: ignore[call-arg]
    solver.genetic_algorithm_iter(100, selection_method_enum='RANDOM')  # type: ignore[arg-type]
    solver.genetic_algorithm_time(1, population_size=2.5)  # type: ignore[arg-type]
    solver.output_benchmark_results('folder', include_plotlyjs=False)  # type: ignore[arg-type]
    print(solver.solution.makespan)  # type: ignore[union-attr]
