"""
Tests the include_plotlyjs parameter, which decides where the html files that JSSP writes get plotly.js from.
"""

import datetime
import re
from html.parser import HTMLParser

import pytest
from plotly.offline import get_plotlyjs

START_DATE = datetime.date(2026, 12, 30)

REPORT_PLOTS = [
    'ga_gantt_chart.html',
    'ga_makespans.html',
    'neighborhood_sizes.html',
    'tabu_list_sizes.html',
    'ts_gantt_chart.html',
    'ts_makespans.html',
]

# plotly.js has more than 4 million characters. A page without it only has the data of its plot.
MAX_SIZE_WITHOUT_PLOTLYJS = 300_000


class Page(HTMLParser):
    """
    The parts of a html file that matter here: how many copies of plotly.js are in it, the addresses of everything it
    loads, and the scripts that draw its plots.
    """

    def __init__(self, path):
        super().__init__()
        self.size = path.stat().st_size
        self.external = []
        self.plots = []
        self._in_script = False

        text = path.read_text(encoding='utf-8')
        plotlyjs = get_plotlyjs()
        self.copies_of_plotlyjs = text.count(plotlyjs)
        # plotly.js is left out, so that its source code cannot be mistaken for a part of the page
        self.feed(text.replace(plotlyjs, ''))
        self.close()

    def handle_starttag(self, tag, attrs):
        self._in_script = tag == 'script'
        self.external += [value for name, value in attrs if name == 'src' or (tag == 'link' and name == 'href')]

    def handle_endtag(self, tag):
        self._in_script = False

    def handle_data(self, data):
        if self._in_script and 'Plotly.newPlot(' in data:
            # every plot has a random id
            self.plots.append(re.sub(r'[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}', 'id', data))


def check_self_contained(page):
    assert page.external == []
    assert page.copies_of_plotlyjs == 1
    assert len(page.plots) == 1


def check_loads_plotlyjs(page, address):
    (external,) = page.external
    assert re.fullmatch(address, external)
    assert page.copies_of_plotlyjs == 0
    assert page.size < MAX_SIZE_WITHOUT_PLOTLYJS
    assert len(page.plots) == 1


# where the pages load plotly.js from
CDN = r'https://cdn\.plot\.ly/plotly-[\d.]+\.min\.js'
FILE = r'plotly\.min\.js'


@pytest.fixture
def solution(csv_data_solution_factory):
    return csv_data_solution_factory.get_solution()


@pytest.mark.parametrize('options', [{}, {'include_plotlyjs': True}])
def test_gantt_chart_is_self_contained_by_default(solution, tmp_path, options):
    solution.create_gantt_chart_html_file(tmp_path / 'chart.html', **options)

    check_self_contained(Page(tmp_path / 'chart.html'))
    assert [path.name for path in tmp_path.iterdir()] == ['chart.html']


def test_gantt_chart_with_plotlyjs_from_cdn(solution, tmp_path):
    solution.create_gantt_chart_html_file(tmp_path / 'chart.html', include_plotlyjs='cdn')

    check_loads_plotlyjs(Page(tmp_path / 'chart.html'), CDN)
    assert [path.name for path in tmp_path.iterdir()] == ['chart.html']


def test_gantt_charts_with_plotlyjs_in_directory(solution, tmp_path):
    for name in ('chart_1.html', 'chart_2.html'):
        solution.create_gantt_chart_html_file(tmp_path / 'charts' / name, include_plotlyjs='directory')
        check_loads_plotlyjs(Page(tmp_path / 'charts' / name), FILE)

    assert sorted(path.name for path in (tmp_path / 'charts').iterdir()) == [
        'chart_1.html',
        'chart_2.html',
        'plotly.min.js',
    ]
    assert (tmp_path / 'charts' / 'plotly.min.js').read_text(encoding='utf-8') == get_plotlyjs()


def test_gantt_chart_is_the_same_for_every_value(solution, tmp_path):
    plots = []
    for value in (True, 'cdn', 'directory'):
        path = tmp_path / f'{value}.html'
        # the date is given because the default is today, which can change between two charts
        solution.create_gantt_chart_html_file(path, start_date=START_DATE, include_plotlyjs=value)
        plots += Page(path).plots

    assert len(plots) == 3
    assert len(set(plots)) == 1


def test_benchmark_report_is_self_contained_by_default(benchmark_solver, tmp_path):
    benchmark_solver.output_benchmark_results(tmp_path, auto_open=False)

    assert sorted(path.name for path in tmp_path.glob('*.html')) == sorted([*REPORT_PLOTS, 'index.html'])
    for name in REPORT_PLOTS:
        check_self_contained(Page(tmp_path / name))
    assert not list(tmp_path.glob('*.js'))

    # the index only has links to the plots
    index = Page(tmp_path / 'index.html')
    assert index.external == []
    assert index.copies_of_plotlyjs == 0


@pytest.mark.parametrize(
    'value, address, js_files',
    [pytest.param('cdn', CDN, [], id='cdn'), pytest.param('directory', FILE, ['plotly.min.js'], id='directory')],
)
def test_benchmark_report_without_a_copy_per_plot(benchmark_solver, tmp_path, value, address, js_files):
    benchmark_solver.output_benchmark_results(tmp_path, auto_open=False, include_plotlyjs=value)

    assert sorted(path.name for path in tmp_path.glob('*.html')) == sorted([*REPORT_PLOTS, 'index.html'])
    for name in REPORT_PLOTS:
        check_loads_plotlyjs(Page(tmp_path / name), address)
    assert [path.name for path in tmp_path.glob('*.js')] == js_files


@pytest.mark.parametrize('value', [False, None, 1, 'CDN', 'require', 'https://example.com/plotly.min.js'])
def test_other_values_are_refused(solution, benchmark_solver, tmp_path, value):
    message = f"include_plotlyjs must be True .* 'cdn' .* or 'directory' .*, not {re.escape(repr(value))}$"

    with pytest.raises(ValueError, match=message):
        solution.create_gantt_chart_html_file(tmp_path / 'charts' / 'chart.html', include_plotlyjs=value)
    with pytest.raises(ValueError, match=message):
        benchmark_solver.output_benchmark_results(tmp_path / 'report', auto_open=False, include_plotlyjs=value)

    # refused before anything is written
    assert not list(tmp_path.iterdir())
