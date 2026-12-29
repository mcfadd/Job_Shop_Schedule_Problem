"""
Makes the example output that the docs and README.md show, from the instances in data/:

- docs/_static/gantt_chart.png          Gantt chart of a schedule for data/setup_times_example
- docs/_static/Schedule.xlsx            the same schedule within working hours
- docs/_static/schedule_beginning.csv   its first rows, a table in docs/getting_started.rst
- docs/_static/example_benchmark/       benchmark report of both algorithms for the instance Mk10

Run it again after a change of the algorithms or of what the output looks like, look at the result and commit it.
It takes about half a minute.

The searches are bounded by iterations and have a seed, and the schedules start on a fixed date. So on the same computer
the output only changes if JSSP, plotly or XlsxWriter changes. The image is the exception, a new version of Chrome can
change it too. On another operating system the Excel files have the same content but not the same bytes: XlsxWriter uses
its line ends, and the compression can differ.

Usage:
    pip install -e ".[benchmark,excel]"       # kaleido, which needs Chrome to export the image, and openpyxl
    python tools/make_docs_output.py
    python tools/make_docs_output.py --no-image --output-dir output/docs
"""

import argparse
import csv
import datetime
import re
import zipfile
from itertools import islice
from pathlib import Path

from JSSP import FJSData, SolutionFactory, Solver, SpreadsheetData
from JSSP.tabu_search import TabuSearchAgent

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / 'data'
OUTPUT_DIR = REPO_ROOT / 'docs' / '_static'

SEED = 2026
START_DATE = datetime.date(2026, 1, 5)

# about the width that GitHub gives to an image in a README
IMAGE_WIDTH, IMAGE_HEIGHT = 900, 500
# three rows of headers and six operations, and the columns of the first two machines
TABLE_ROWS, TABLE_COLUMNS = 3 + 2 * 6, (0, 1, 2, 4, 5, 6)


def find_example_schedule(iterations):
    folder = DATA_DIR / 'setup_times_example'
    data = SpreadsheetData(
        folder / 'sequenceDependencyMatrix.csv',
        folder / 'machineRunSpeed.csv',
        folder / 'jobTasks.csv',
    )
    # one search is enough here, and without Solver it needs no worker processes
    initial_solution = SolutionFactory(data, seed=SEED).get_solution()
    return TabuSearchAgent(iterations, time_condition=False, initial_solution=initial_solution, seed=SEED).start()


def write_gantt_chart(solution, path):
    figure = solution.create_gantt_chart_figure(
        title='50 jobs, 222 operations, 8 machines', start_date=START_DATE, continuous=True
    )
    figure.write_image(path, width=IMAGE_WIDTH, height=IMAGE_HEIGHT, scale=2)


def write_beginning_of_schedule(xlsx_path, csv_path):
    # not at the top of the file, because the worker processes import the file too and do not need it
    import openpyxl

    workbook = openpyxl.load_workbook(xlsx_path, read_only=True)
    rows = [list(row) for row in islice(workbook.active.iter_rows(values_only=True), TABLE_ROWS)]
    workbook.close()
    with open(csv_path, 'w', encoding='utf-8', newline='') as csv_file:
        writer = csv.writer(csv_file, lineterminator='\n')
        writer.writerows([[row[column] for column in TABLE_COLUMNS] for row in rows])


def write_benchmark_report(folder, iterations):
    """
    Runs the benchmark example of docs/examples.rst, keep the two alike.
    """
    solver = Solver(FJSData(DATA_DIR / 'fjs_data' / 'Brandimarte' / 'Brandimarte_Mk10.fjs'))
    solver.tabu_search_iter(iterations, num_processes=4, seed=SEED, benchmark=True)
    solver.genetic_algorithm_iter(iterations, population_size=200, seed=SEED, benchmark=True)
    # every page would have a copy of plotly.js otherwise, 4.7 MB each
    solver.output_benchmark_results(folder, title='Example Benchmark', auto_open=False, include_plotlyjs='cdn')

    # the schedules in a report start on the current day, so they are written once more with the fixed date
    best_solutions = {
        'ts': min(agent.best_solution for agent in solver.ts_agent_list),
        'ga': solver.ga_agent.best_solution,
    }
    for name, solution in best_solutions.items():
        solution.create_schedule_xlsx_file(folder / f'{name}_schedule.xlsx', start_date=START_DATE, continuous=True)
        solution.create_gantt_chart_html_file(
            folder / f'{name}_gantt_chart.html', start_date=START_DATE, continuous=True, include_plotlyjs='cdn'
        )


def make_html_repeatable(path):
    """
    Replaces the random id that plotly gives to a plot, and the line ends of Windows.
    """
    text = path.read_text(encoding='utf-8')
    text = re.sub(r'\b[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[0-9a-f]{4}-[0-9a-f]{12}\b', path.stem, text)
    path.write_text(text, encoding='utf-8', newline='\n')


def make_xlsx_repeatable(path):
    """
    Replaces the time at which an Excel file was made.
    """
    with zipfile.ZipFile(path) as archive:
        members = [(info, archive.read(info)) for info in archive.infolist()]
    with zipfile.ZipFile(path, 'w') as archive:
        for info, content in members:
            if info.filename == 'docProps/core.xml':
                content = re.sub(rb'>[\d-]+T[\d:]+Z<', f'>{START_DATE}T00:00:00Z<'.encode(), content)
            archive.writestr(info, content)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--output-dir', type=Path, default=OUTPUT_DIR, help='where to write the files')
    parser.add_argument('--iterations', type=int, default=1000, help='length of every search, fewer for a quick try')
    parser.add_argument('--no-image', action='store_true', help='leave out gantt_chart.png, which needs Chrome')
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    report = args.output_dir / 'example_benchmark'

    solution = find_example_schedule(args.iterations)
    solution.create_schedule_xlsx_file(args.output_dir / 'Schedule.xlsx', start_date=START_DATE)
    write_beginning_of_schedule(args.output_dir / 'Schedule.xlsx', args.output_dir / 'schedule_beginning.csv')
    write_benchmark_report(report, args.iterations)

    for path in report.glob('*.html'):
        make_html_repeatable(path)
    for path in (args.output_dir / 'Schedule.xlsx', *report.glob('*.xlsx')):
        make_xlsx_repeatable(path)
    # the last step, because kaleido sometimes cannot close Chrome on a busy machine, and then the script does not end
    if not args.no_image:
        write_gantt_chart(solution, args.output_dir / 'gantt_chart.png')
    print(f'wrote the example output to {args.output_dir}')


# tabu search runs in worker processes, which import this file again when they start
if __name__ == '__main__':
    main()
