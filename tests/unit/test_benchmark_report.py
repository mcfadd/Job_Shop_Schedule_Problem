"""
Tests index.html of the benchmark report: its numbers, its encoding and its links.
"""

import functools
import re
import statistics
from html.parser import HTMLParser
from urllib.parse import urlsplit

import pytest

from JSSP.genetic_algorithm import GASelectionEnum
from JSSP.tabu_search import TabuSearchAgent

LINKS = {
    'Tabu Search': [
        'neighborhood_sizes.html',
        'tabu_list_sizes.html',
        'ts_gantt_chart.html',
        'ts_makespans.html',
        'ts_schedule.xlsx',
    ],
    'Genetic Algorithm': ['ga_gantt_chart.html', 'ga_makespans.html', 'ga_schedule.xlsx'],
}


class Index(HTMLParser):
    """
    The text, the links and the declared encoding of an index.html.
    """

    def __init__(self, path):
        super().__init__()
        self.links = []
        self.charset = None
        self.lines = []
        # latin-1 can read every file, and a browser also looks for the encoding before it knows it
        self.feed(path.read_bytes().decode('latin-1'))
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'a':
            self.links.append(attrs['href'])
        if tag == 'meta' and 'charset' in attrs:
            self.charset = attrs['charset']

    def handle_data(self, data):
        if data.strip():
            self.lines.append(data.strip())

    def get_statistics(self, algorithm, name):
        """
        Returns the six numbers below a headline as a dictionary, e.g. {'min': 3, ...}.
        """
        start = self.lines.index(name, self.lines.index(algorithm)) + 1
        return {key: int(value) for key, value in (line.split(' = ') for line in self.lines[start : start + 6])}


def expected_statistics(values):
    return {
        'min': round(min(values)),
        'median': round(statistics.median(values)),
        'max': round(max(values)),
        'standard deviation': round(statistics.stdev(values)),
        'variance': round(statistics.variance(values)),
        'mean': round(statistics.mean(values)),
    }


def test_statistics(benchmark_solver, csv_data_solution_factory, tmp_path):
    benchmark_solver.ts_agent_list = [
        TabuSearchAgent(
            iterations,
            False,
            csv_data_solution_factory.get_solution(),
            neighborhood_size=5,
            benchmark=True,
        )
        for iterations in (1, 2, 6)
    ]
    for ts_agent in benchmark_solver.ts_agent_list:
        ts_agent.start()

    benchmark_solver.output_benchmark_results(tmp_path, auto_open=False)

    index = Index(tmp_path / 'index.html')
    assert index.get_statistics('Tabu Search', 'Iteration Statistics') == {
        'min': 1,
        'median': 2,
        'max': 6,
        'standard deviation': 3,
        'variance': 7,
        'mean': 3,
    }

    ts_agents, ga_agent = benchmark_solver.ts_agent_list, benchmark_solver.ga_agent
    for algorithm, initial_solutions, final_solutions in (
        ('Tabu Search', [agent.initial_solution for agent in ts_agents], [agent.best_solution for agent in ts_agents]),
        ('Genetic Algorithm', ga_agent.initial_population, ga_agent.result_population),
    ):
        for name, solutions in (('Initial', initial_solutions), ('Final', final_solutions)):
            assert index.get_statistics(algorithm, f'{name} Makespan Statistics') == expected_statistics(
                [solution.makespan for solution in solutions]
            )


@pytest.mark.parametrize('title', ['Übersicht für März', 'Планирование', '生産計画', 'a < b & c'])
def test_title_in_any_language(benchmark_solver, tmp_path, title):
    benchmark_solver.output_benchmark_results(tmp_path, title=title, auto_open=False)

    path = tmp_path / 'index.html'
    charset = Index(path).charset
    assert charset is not None
    # a browser looks for the encoding only at the beginning of the file
    assert path.read_bytes().index(b'charset') < 1024
    text = path.read_text(encoding=charset)
    escaped_title = title.replace('&', '&amp;').replace('<', '&lt;')
    assert re.findall('<title>(.*)</title>', text) == [escaped_title]
    assert re.findall('<h2>(.*)</h2>', text) == [escaped_title]


def test_links_work_after_the_folder_was_moved(benchmark_solver, tmp_path):
    benchmark_solver.output_benchmark_results(tmp_path / 'report', auto_open=False)
    moved = (tmp_path / 'report').rename(tmp_path / 'moved report')

    links = [urlsplit(link) for link in Index(moved / 'index.html').links]
    assert [link.geturl() for link in links if link.scheme or link.netloc or link.path.startswith('/')] == []
    assert sorted((moved / link.path).relative_to(moved).as_posix() for link in links) == sorted(
        LINKS['Tabu Search'] + LINKS['Genetic Algorithm']
    )
    for link in links:
        assert (moved / link.path).is_file()


@pytest.mark.parametrize('with_benchmark', LINKS)
def test_report_leaves_out_an_algorithm_without_benchmark_data(
    benchmark_solver, csv_data_solution_factory, tmp_path, with_benchmark
):
    if with_benchmark == 'Tabu Search':
        benchmark_solver.genetic_algorithm_iter(1, population_size=10)
    else:
        ts_agent = TabuSearchAgent(1, False, csv_data_solution_factory.get_solution(), neighborhood_size=5)
        ts_agent.start()
        benchmark_solver.ts_agent_list = [ts_agent]

    benchmark_solver.output_benchmark_results(tmp_path, auto_open=False)

    index = Index(tmp_path / 'index.html')
    assert [line for line in index.lines if line in LINKS] == [with_benchmark]
    assert sorted(link.removeprefix('./') for link in index.links) == LINKS[with_benchmark]


def _first_solution(population, selection_size, rng=None):
    return population.pop(0)


@pytest.mark.parametrize(
    'selection_method, uses_selection_size',
    [
        (GASelectionEnum.TOURNAMENT, True),
        (GASelectionEnum.RANDOM, False),
        (GASelectionEnum.FITNESS_PROPORTIONATE, False),
        (_first_solution, True),
        (functools.partial(_first_solution, rng=None), True),
    ],
    ids=['TOURNAMENT', 'RANDOM', 'FITNESS_PROPORTIONATE', 'function', 'partial'],
)
def test_selection_size_is_shown_if_it_is_used(benchmark_solver, tmp_path, selection_method, uses_selection_size):
    benchmark_solver.genetic_algorithm_iter(
        1, population_size=10, selection_method_enum=selection_method, selection_size=3, benchmark=True
    )

    benchmark_solver.output_benchmark_results(tmp_path, auto_open=False)

    assert ('selection size = 3' in Index(tmp_path / 'index.html').lines) == uses_selection_size
