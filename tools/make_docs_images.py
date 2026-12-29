"""
Draws the images that README.md and docs/examples.rst show:

- docs/_static/gantt_chart.png: Gantt chart of a schedule for data/setup_times_example

Run it again after a change of how the charts look, and look at the result. It takes about 15 seconds.

The schedule is the result of a short run of the genetic algorithm. The random numbers have a fixed seed, so the chart
always shows the same schedule, unless the algorithm changed. It is not meant to be a good one.

Usage:
    pip install -e ".[benchmark]"     # kaleido, which needs Chrome to export the image
    python tools/make_docs_images.py
"""

import argparse
import datetime
import random
from pathlib import Path

import numpy as np

from JSSP import SolutionFactory, SpreadsheetData
from JSSP.genetic_algorithm import GeneticAlgorithmAgent

REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLE_DATA = REPO_ROOT / 'data' / 'setup_times_example'
IMAGE_DIR = REPO_ROOT / 'docs' / '_static'

# about the width that GitHub gives to an image in a README
WIDTH, HEIGHT = 900, 500


def make_example_solution():
    data = SpreadsheetData(
        EXAMPLE_DATA / 'sequenceDependencyMatrix.csv',
        EXAMPLE_DATA / 'machineRunSpeed.csv',
        EXAMPLE_DATA / 'jobTasks.csv',
    )
    random.seed(0)
    np.random.seed(0)
    # the agent runs in this process, unlike tabu search, whose workers have random numbers of their own
    agent = GeneticAlgorithmAgent(200, SolutionFactory(data).get_n_solutions(200), selection_size=5)
    agent.start()
    return agent.best_solution


def write_gantt_chart(solution, path):
    figure = solution.create_gantt_chart_figure(
        title='50 jobs, 222 operations, 8 machines',
        # a fixed date keeps the image the same every time it is drawn
        start_date=datetime.date(2026, 1, 5),
        continuous=True,
    )
    figure.write_image(path, width=WIDTH, height=HEIGHT, scale=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--output-dir', type=Path, default=IMAGE_DIR, help='where to write the images')
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    path = args.output_dir / 'gantt_chart.png'
    write_gantt_chart(make_example_solution(), path)
    print(f'wrote {path}')


if __name__ == '__main__':
    main()
