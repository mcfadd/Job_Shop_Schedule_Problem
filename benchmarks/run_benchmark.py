"""
Benchmarks JSSP's tabu search and genetic algorithm on the Brandimarte flexible job shop
instances and records how far the makespans are from the best known values.

Every makespan that is written to the results file has been re-derived by `verify_schedule`,
which shares no code with JSSP: it parses the instance file itself and rebuilds the schedule
from the solution's operation list. A run whose schedule is infeasible, whose makespan does
not match, or which beats a proven lower bound aborts the benchmark instead of being recorded.

Usage (from the repository root, with JSSP installed):

    python benchmarks/run_benchmark.py                      # all ten instances, 5 runs each
    python benchmarks/run_benchmark.py --instances Mk01 Mk02 --runs 2
    python benchmarks/run_benchmark.py --verify-only        # re-check the stored schedules

Then `python benchmarks/make_report.py` turns the results file into the table and figures.
"""

import argparse
import datetime
import json
import os
import platform
import statistics
import subprocess
import time
from importlib.metadata import version
from pathlib import Path

# JSSP and numpy are imported inside the functions that run a search. Checking stored
# results (--verify-only) therefore needs nothing but the standard library, which is also
# the proof that the checker does not lean on JSSP.

REPO_ROOT = Path(__file__).resolve().parent.parent
BEST_KNOWN_FILE = Path(__file__).resolve().parent / 'best_known.json'
DEFAULT_OUTPUT = Path(__file__).resolve().parent / 'results' / 'brandimarte.json'

# Both algorithms stop after a fixed number of iterations rather than a fixed time, so the
# amount of search does not depend on how fast or how busy the machine is. Every run passes its
# seed to the solver, so the same version of JSSP repeats it exactly.
TABU_SEARCH_PARAMETERS = {
    'iterations': 1000,
    'num_processes': 4,
    'num_solutions_per_process': 1,
    'tabu_list_size': 20,
    'neighborhood_size': 200,
    # Upper limit on the time spent generating one neighborhood. A search with a seed that is
    # bounded by iterations does not use it: it limits the number of attempts instead (four per
    # solution of the neighborhood), so that the same seed gives the same result.
    'neighborhood_wait': 5.0,
    'probability_change_machine': 0.8,
    'reset_threshold': 100,
}
GENETIC_ALGORITHM_PARAMETERS = {
    'iterations': 1000,
    'population_size': 200,
    'selection_method_enum': 'TOURNAMENT',
    'selection_size': 5,
    'mutation_probability': 0.8,
}


def parse_fjs(path):
    """
    Parses a .fjs file independently of JSSP.

    :returns: list of jobs, a job is a list of operations, an operation is a dict {machine (0 based): duration}
    """
    lines = [line.split() for line in Path(path).read_text().splitlines() if line.strip()]
    number_of_jobs = int(lines[0][0])
    jobs = []
    for row in lines[1 : 1 + number_of_jobs]:
        row = [int(value) for value in row]
        operations = []
        i = 1
        for _ in range(row[0]):
            number_of_machines = row[i]
            i += 1
            operations.append({row[i + 2 * k] - 1: row[i + 2 * k + 1] for k in range(number_of_machines)})
            i += 2 * number_of_machines
        if i != len(row):
            raise ValueError(f'{path}: unexpected data at the end of a job line')
        jobs.append(operations)
    return jobs


def rebuild_schedule(jobs, operation_list, sequences=None, setup_times=None):
    """
    Rebuilds the schedule that an operation list describes.

    Operations are scheduled in list order. Each one starts with its setup, as soon as its machine is free and all
    tasks of its job with a lower sequence number have ended. Tasks of a job with the same sequence number may overlap.
    Raises ValueError if the list is not a feasible, complete solution.

    The benchmark instances have neither shared sequence numbers nor setup times. The test suite uses this function
    too, and its csv instances have both.

    :param jobs: instance as returned by parse_fjs
    :param operation_list: rows of [job, task, sequence, machine]
    :param sequences: sequence number of every task, one list per job. None: the tasks of a job run one after the other
    :param setup_times: setup_times[job, task][previous_job, previous_task] is the setup time of a task that runs
        directly after the previous one on a machine, negative if that is not allowed. None: there are no setup times
    :returns: list of (start of the setup, end of the setup, end) in the order of operation_list
    """
    if sequences is None:
        sequences = [range(len(tasks)) for tasks in jobs]
    ends = [{} for _ in jobs]  # ends[job][task] of the tasks that are scheduled
    last_on_machine = {}  # machine: (job, task, end)
    schedule = []

    for job, task, sequence, machine in operation_list:
        if not (0 <= job < len(jobs) and 0 <= task < len(jobs[job])):
            raise ValueError(f'job {job} task {task} is not in the instance')
        if task in ends[job]:
            raise ValueError(f'job {job}: task {task} is scheduled twice')
        if sequence != sequences[job][task]:
            raise ValueError(f'job {job} task {task} has sequence number {sequences[job][task]}, not {sequence}')
        if machine not in jobs[job][task]:
            raise ValueError(f'job {job} task {task} cannot run on machine {machine}')

        start = 0
        for other_task, other_sequence in enumerate(sequences[job]):
            if other_sequence < sequence:
                if other_task not in ends[job]:
                    raise ValueError(f'job {job}: task {task} is scheduled out of order, before task {other_task}')
                start = max(start, ends[job][other_task])

        setup = 0
        if machine in last_on_machine:
            previous_job, previous_task, machine_free = last_on_machine[machine]
            start = max(start, machine_free)
            if setup_times is not None:
                setup = setup_times[job, task][previous_job, previous_task]
            if setup < 0:
                raise ValueError(
                    f'job {job} task {task} must not run directly after job {previous_job} task {previous_task}, '
                    f'as it does on machine {machine}'
                )

        end = start + setup + jobs[job][task][machine]
        schedule.append((start, start + setup, end))
        ends[job][task] = end
        last_on_machine[machine] = (job, task, end)

    for job, tasks in enumerate(jobs):
        if len(ends[job]) != len(tasks):
            raise ValueError(f'job {job}: only {len(ends[job])} of {len(tasks)} tasks are scheduled')

    return schedule


def verify_schedule(jobs, operation_list):
    """
    Rebuilds the schedule that an operation list describes and returns its makespan.

    Raises ValueError if the list is not a feasible, complete solution, see rebuild_schedule.
    """
    return max(end for _, _, end in rebuild_schedule(jobs, operation_list))


def check_result(instance_name, reference, jobs, operation_list, reported_makespan):
    verified = verify_schedule(jobs, operation_list)
    if abs(verified - reported_makespan) > 1e-9:
        raise RuntimeError(
            f'{instance_name}: JSSP reported makespan {reported_makespan} but the schedule evaluates to {verified}'
        )
    if verified < reference['lower_bound']:
        raise RuntimeError(
            f'{instance_name}: makespan {verified} is below the lower bound '
            f'{reference["lower_bound"]}, the instance or the reference value is wrong'
        )
    return verified


def run_tabu_search(data, seed):
    from JSSP import Solver

    solver = Solver(data)
    start = time.perf_counter()
    solution = solver.tabu_search_iter(**TABU_SEARCH_PARAMETERS, seed=seed)
    return solution, time.perf_counter() - start


def run_genetic_algorithm(data, seed):
    from JSSP import Solver
    from JSSP.genetic_algorithm import GASelectionEnum

    parameters = dict(GENETIC_ALGORITHM_PARAMETERS)
    parameters['selection_method_enum'] = getattr(GASelectionEnum, parameters['selection_method_enum'])
    solver = Solver(data)
    start = time.perf_counter()
    solution = solver.genetic_algorithm_iter(**parameters, seed=seed)
    return solution, time.perf_counter() - start


ALGORITHMS = {'tabu_search': run_tabu_search, 'genetic_algorithm': run_genetic_algorithm}


def git_commit():
    try:
        commit = subprocess.run(
            ['git', 'rev-parse', 'HEAD'], cwd=REPO_ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
        dirty = subprocess.run(
            ['git', 'status', '--porcelain', '--', 'src'], cwd=REPO_ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
        return commit + (' (with uncommitted changes under src/)' if dirty else '')
    except (OSError, subprocess.CalledProcessError):
        return 'unknown'


def environment():
    return {
        'date_utc': datetime.datetime.now(datetime.UTC).strftime('%Y-%m-%d'),
        'jssp_version': version('JSSP'),
        'git_commit': git_commit(),
        'python': platform.python_version(),
        'numpy': version('numpy'),
        'platform': platform.platform(),
        'processor': platform.processor(),
        'logical_cpus': os.cpu_count(),
    }


def summarize(runs):
    makespans = [run['makespan'] for run in runs]
    return {
        'best': min(makespans),
        'mean': statistics.mean(makespans),
        'worst': max(makespans),
        'median_seconds': statistics.median(run['seconds'] for run in runs),
    }


def run_benchmark(instance_names, number_of_runs, output_path):
    from JSSP import FJSData

    best_known = json.loads(BEST_KNOWN_FILE.read_text())
    results = {
        'environment': environment(),
        'runs_per_algorithm': number_of_runs,
        'parameters': {'tabu_search': TABU_SEARCH_PARAMETERS, 'genetic_algorithm': GENETIC_ALGORITHM_PARAMETERS},
        'reference': best_known['source'],
        'instances': {},
    }

    for instance_name in instance_names:
        reference = best_known['instances'][instance_name]
        instance_file = REPO_ROOT / reference['file']
        data = FJSData(instance_file)
        jobs = parse_fjs(instance_file)

        entry = {
            'file': reference['file'],
            'jobs': len(jobs),
            'machines': len({machine for job in jobs for operation in job for machine in operation}),
            'operations': sum(len(job) for job in jobs),
            'lower_bound': reference['lower_bound'],
            'upper_bound': reference['upper_bound'],
            'algorithms': {},
        }

        for algorithm, run in ALGORITHMS.items():
            runs = []
            best_schedule = None
            for run_index in range(number_of_runs):
                seed = run_index
                solution, seconds = run(data, seed)
                operation_list = [[int(value) for value in row] for row in solution.operation_2d_array]
                makespan = check_result(instance_name, reference, jobs, operation_list, solution.makespan)
                runs.append({'seed': seed, 'makespan': makespan, 'seconds': round(seconds, 2)})
                if best_schedule is None or makespan < best_schedule['makespan']:
                    best_schedule = {'makespan': makespan, 'operations': operation_list}
                print(
                    f'{instance_name} {algorithm} run {run_index + 1}/{number_of_runs}: '
                    f'makespan {makespan} in {seconds:.1f}s',
                    flush=True,
                )

            entry['algorithms'][algorithm] = {**summarize(runs), 'runs': runs, 'best_schedule': best_schedule}

        results['instances'][instance_name] = entry
        # written after every instance, so an interrupted benchmark keeps what it has finished
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(results, indent=1) + '\n')

    print(f'results written to {output_path}')


def verify_results(output_path):
    """Re-derives every stored best schedule and checks it against the stored makespan."""
    results = json.loads(output_path.read_text())
    for instance_name, entry in results['instances'].items():
        jobs = parse_fjs(REPO_ROOT / entry['file'])
        for algorithm, result in entry['algorithms'].items():
            schedule = result['best_schedule']
            makespan = verify_schedule(jobs, schedule['operations'])
            if makespan != schedule['makespan'] or makespan != result['best']:
                raise SystemExit(
                    f'{instance_name} {algorithm}: stored makespan {result["best"]}, schedule gives {makespan}'
                )
            if makespan < entry['lower_bound']:
                raise SystemExit(f'{instance_name} {algorithm}: makespan {makespan} is below the lower bound')
            print(f'{instance_name} {algorithm}: best makespan {makespan} verified')


def main():
    all_instances = list(json.loads(BEST_KNOWN_FILE.read_text())['instances'])
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        '--instances',
        nargs='+',
        default=all_instances,
        choices=all_instances,
        metavar='NAME',
        help='instances to run, default: all of %(choices)s',
    )
    parser.add_argument('--runs', type=int, default=5, help='independent runs per algorithm and instance (default 5)')
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT, help='results file (default %(default)s)')
    parser.add_argument(
        '--verify-only',
        action='store_true',
        help='do not run anything, re-check the schedules stored in the results file',
    )
    args = parser.parse_args()

    if args.verify_only:
        verify_results(args.output)
    else:
        run_benchmark(args.instances, args.runs, args.output)


# tabu search starts worker processes, which import this file again
if __name__ == '__main__':
    main()
