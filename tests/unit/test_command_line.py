"""
Tests of the command jssp.

Those that need a process of their own run the installed command, the others call its main function.
"""

import csv
import datetime
import inspect
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import sysconfig
from importlib.metadata import version
from types import SimpleNamespace

import numpy as np
import pytest

from JSSP import FJSData, SolutionFactory, Solver, _cli
from tests.schedule_checker import (
    check_excel_file,
    check_gantt_chart,
    check_solution,
    read_csv_instance,
    read_fjs_instance,
    rebuild_schedule,
)
from tests.util import fjs_data, setup_times_example

MK01 = fjs_data / 'Brandimarte' / 'Brandimarte_Mk01.fjs'

# No test may hang. A command takes a few seconds, most of them to import pandas and plotly in every process.
TIME_LIMIT = 120


def run_installed_command(*arguments, **kwargs):
    command = shutil.which('jssp', path=sysconfig.get_path('scripts'))
    assert command is not None, 'the command jssp is not installed, run `pip install -e .` again'
    return subprocess.run([command, *map(str, arguments)], text=True, timeout=TIME_LIMIT, **kwargs)


@pytest.fixture
def run(capsys):
    """
    Returns a function that runs a command in this process and returns its exit code, its stdout and its stderr.
    """
    handlers = {number: signal.getsignal(number) for number in (signal.SIGINT, signal.SIGTERM)}

    def run_main(*arguments):
        try:
            exit_code = _cli.main([str(argument) for argument in arguments])
        except SystemExit as e:
            exit_code = e.code
        return exit_code, *capsys.readouterr()

    yield run_main
    for number, handler in handlers.items():
        signal.signal(number, handler)


@pytest.fixture
def no_search(monkeypatch):
    monkeypatch.setattr(_cli, '_search', lambda *_: pytest.fail('there is a mistake, but the search was started'))


def check_result(instance, result):
    """
    Checks a result in JSON format with the independent checker, and returns it in the form that the checker takes.
    """
    machine_makespans = {machine: 0 for jobs in instance.jobs for task in jobs for machine in task}
    for operation in result['operations']:
        machine_makespans[operation['machine']] = operation['end']
    solution = SimpleNamespace(
        operation_2d_array=[[op[key] for key in ('job', 'task', 'sequence', 'machine')] for op in result['operations']],
        makespan=result['makespan'],
        machine_makespans=[machine_makespans[machine] for machine in range(len(machine_makespans))],
    )
    check_solution(instance, solution)
    times = [[op[key] for key in ('start', 'setup_end', 'end')] for op in result['operations']]
    np.testing.assert_allclose(times, rebuild_schedule(instance, solution), rtol=1e-9, atol=1e-9)
    assert max(op['end'] for op in result['operations']) == result['makespan']
    return solution


def test_installed_command(tmp_path):
    # in a folder that does not exist yet
    gantt, excel, result = (tmp_path / 'new' / name for name in ('gantt.html', 'schedule.xlsx', 'result.json'))

    process = run_installed_command(
        *('solve', MK01, '--tabu-search', '--time', 1, '--processes', 2),
        *('--gantt', gantt, '--excel', excel, '--json', result),
        capture_output=True,
    )

    # no progress bar, because stderr is not a terminal
    assert (process.returncode, process.stderr) == (0, '')
    result = json.loads(result.read_text())
    assert process.stdout.splitlines() == [
        f'makespan: {result["makespan"]:.0f} minutes',
        f'gantt chart: {gantt}',
        f'Excel file: {excel}',
        f'JSON file: {tmp_path / "new" / "result.json"}',
    ]
    assert result['instance'] == str(MK01)
    assert result['algorithm'] == 'tabu-search'
    assert result['parameters'] == {'time': 1, 'iterations': None, 'processes': 2}
    assert result['jssp_version'] == version('JSSP')

    instance = read_fjs_instance(MK01)
    solution = check_result(instance, result)
    check_excel_file(instance, solution, excel, continuous=True)
    # plotly.js is in the file
    assert gantt.stat().st_size > 1_000_000
    assert 'Brandimarte_Mk01.fjs' in gantt.read_text(encoding='utf-8')


@pytest.mark.parametrize('algorithm', ['--tabu-search', '--genetic-algorithm'])
def test_seed_of_a_run_without_a_seed_repeats_it(run, algorithm):
    arguments = ['solve', MK01, algorithm, '--iterations', 3]
    if algorithm == '--tabu-search':
        arguments += ['--processes', 2]

    exit_code, stdout, _ = run(*arguments, '--json', '-')
    first = json.loads(stdout)
    assert exit_code == 0
    assert run(*arguments, '--json', '-', '--seed', first['seed']) == (0, stdout, '')

    solver = Solver(FJSData(MK01))
    if algorithm == '--tabu-search':
        solution = solver.tabu_search_iter(3, num_processes=2, seed=first['seed'])
    else:
        solution = solver.genetic_algorithm_iter(3, seed=first['seed'])
    operations = [[op[key] for key in ('job', 'task', 'sequence', 'machine')] for op in first['operations']]
    assert operations == solution.operation_2d_array.tolist()


def test_folder_with_setup_times_and_working_hours(run, csv_instance, monkeypatch, tmp_path):
    figures = []
    # what writes the html file, from which a figure cannot be read back
    monkeypatch.setattr('JSSP.solution._schedule_creator.plot', lambda figure, **_: figures.append(figure))

    exit_code, stdout, stderr = run(
        *('solve', setup_times_example, '--genetic-algorithm', '--iterations', 1, '--json', '-'),
        *('--gantt', tmp_path / 'gantt.html', '--excel', tmp_path / 'schedule.xlsx'),
        *('--start-date', '2027-01-04', '--working-hours', '22:00-06:30'),
    )

    assert (exit_code, stderr) == (0, '')
    solution = check_result(csv_instance, json.loads(stdout))
    calendar = {
        'start_date': datetime.date(2027, 1, 4),
        'start_time': datetime.time(22),
        'end_time': datetime.time(6, 30),
    }
    check_excel_file(csv_instance, solution, tmp_path / 'schedule.xlsx', **calendar)
    check_gantt_chart(csv_instance, solution, *figures, **calendar)


def test_folder_without_setup_times(run, tmp_path):
    for name in ('machineRunSpeed.csv', 'jobTasks.csv'):
        shutil.copy(setup_times_example / name, tmp_path)
    arguments = ['solve', tmp_path, '--genetic-algorithm', '--iterations', 1, '--json', '-']

    exit_code, stdout, stderr = run(*arguments)

    assert exit_code == 0
    # the file may be missing by mistake
    missing = tmp_path / 'sequenceDependencyMatrix.csv'
    assert stderr == f'jssp: note: there is no {missing}, so all setup times are 0\n'
    assert all(operation['start'] == operation['setup_end'] for operation in json.loads(stdout)['operations'])

    assert run(*arguments, '--quiet')[2] == ''


def test_small_gantt_chart(run, tmp_path):
    gantt = tmp_path / 'gantt.html'

    arguments = ['--genetic-algorithm', '--iterations', 1, '--quiet', '--gantt', gantt, '--gantt-cdn']
    assert run('solve', MK01, *arguments) == (0, '', '')

    assert gantt.stat().st_size < 100_000


@pytest.fixture
def searches(monkeypatch):
    """
    Replaces the searches of the solver. Returns the list of the calls: the name of the method, its budget and the other
    parameters without the seed.
    """
    calls = []

    def replace(name):
        def search(solver, budget, seed, **parameters):
            calls.append((name, budget, parameters))
            solver.ts_agent_list = [None]
            return SolutionFactory(solver.data, seed=seed).get_solution()

        monkeypatch.setattr(Solver, name, search)

    for name in ('tabu_search_time', 'tabu_search_iter', 'genetic_algorithm_time', 'genetic_algorithm_iter'):
        replace(name)
    return calls


@pytest.mark.parametrize(
    'arguments, method, budget, parameters',
    [
        ([], 'tabu_search_time', 30, {'progress_bar': False}),
        (['--tabu-search', '--time', '0.5'], 'tabu_search_time', 0.5, {'progress_bar': False}),
        (['--iterations', '7', '--processes', '3'], 'tabu_search_iter', 7, {'num_processes': 3}),
        (['--genetic-algorithm'], 'genetic_algorithm_time', 30, {'progress_bar': False}),
        (['--genetic-algorithm', '--iterations', '7'], 'genetic_algorithm_iter', 7, {}),
    ],
)
def test_search_and_its_parameters(run, searches, arguments, method, budget, parameters):
    # whatever has no option is not passed, so that the solver uses its default
    assert run('solve', MK01, *arguments)[0] == 0
    assert searches == [(method, budget, parameters)]


def test_summary(run, searches):
    exit_code, stdout, _ = run('solve', MK01, '--iterations', 7)

    assert exit_code == 0
    pattern = r'makespan: \d+ minutes\nseed: (\d+) \(--seed \1 repeats this run\)\n'
    assert re.fullmatch(pattern, stdout)
    assert run('solve', MK01, '--iterations', 7, '--seed', re.search(pattern, stdout)[1]) == (0, stdout, '')

    # no seed repeats a run that ends after a time
    assert re.fullmatch(r'makespan: \d+ minutes\n', run('solve', MK01, '--seed', 1)[1])

    assert run('solve', MK01, '--iterations', 7, '--quiet') == (0, '', '')


@pytest.mark.parametrize('options, expected', [([], True), (['--quiet'], False)])
def test_progress_bar_in_a_terminal(run, searches, monkeypatch, options, expected):
    monkeypatch.setattr(sys.stderr, 'isatty', lambda: True)
    assert run('solve', MK01, *options)[0] == 0
    assert searches == [('tabu_search_time', 30, {'progress_bar': expected})]


@pytest.mark.parametrize(
    'arguments, message',
    [
        ([], 'the following arguments are required: COMMAND'),
        (['solve'], 'the following arguments are required: INSTANCE'),
        (['solve', MK01, '--time', '0'], '--time: expected a number of seconds greater than 0, not 0'),
        (['solve', MK01, '--time', 'nan'], '--time: expected a number of seconds greater than 0, not nan'),
        (['solve', MK01, '--time', 'inf'], '--time: expected a number of seconds greater than 0, not inf'),
        (['solve', MK01, '--time', '1m'], '--time: expected a number of seconds greater than 0, not 1m'),
        (['solve', MK01, '--iterations', '0'], '--iterations: expected an integer that is at least 1, not 0'),
        (['solve', MK01, '--iterations', '1.5'], '--iterations: expected an integer that is at least 1, not 1.5'),
        (['solve', MK01, '--seed', '-1'], '--seed: expected an integer that is at least 0, not -1'),
        (['solve', MK01, '--time', '1', '--iterations', '1'], '--iterations: not allowed with argument --time'),
        (['solve', MK01, '--tabu-search', '--genetic-algorithm'], 'not allowed with argument --tabu-search'),
        (['solve', MK01, '--genetic-algorithm', '--processes', '2'], '--processes is only for --tabu-search'),
        (['solve', MK01, '--gantt', 'a.png'], '--gantt: expected a file name that ends with .html, not a.png'),
        (['solve', MK01, '--gantt', '-'], '--gantt: expected a file name that ends with .html, not -'),
        (['solve', MK01, '--excel', 'a.xls'], '--excel: expected a file name that ends with .xlsx, not a.xls'),
        (['solve', MK01, '--json', MK01], '--json: expected a file name that ends with .json, or - for stdout, not '),
        (['solve', MK01, '--gantt-cdn'], '--gantt-cdn needs --gantt'),
        (['solve', MK01, '--start-date', '2027-01-04'], '--start-date needs --gantt or --excel'),
        (['solve', MK01, '--working-hours', '08:00-20:00'], '--working-hours needs --gantt or --excel'),
        (['solve', MK01, '--start-date', 'today'], '--start-date: expected a date like 2027-01-04, not today'),
        (
            ['solve', MK01, '--working-hours', '8'],
            '--working-hours: expected a start and an end like 08:00-20:00, not 8',
        ),
        (['solve', MK01, '--iter', '1'], 'unrecognized arguments: --iter 1'),
    ],
)
def test_mistake_in_the_arguments(run, no_search, arguments, message):
    exit_code, stdout, stderr = run(*arguments)

    assert (exit_code, stdout) == (2, '')
    assert message in stderr
    assert stderr.startswith('jssp')
    assert stderr.count('\n') == 1


def write(path, text):
    path.parent.mkdir(exist_ok=True)
    path.write_text(text)
    return path


def make_empty_csv_folder(folder):
    write(folder / 'csv' / 'jobTasks.csv', '')
    return write(folder / 'csv' / 'machineRunSpeed.csv', '').parent


@pytest.mark.parametrize(
    'make_instance, message',
    [
        (lambda folder: folder / 'missing.fjs', '{instance}: No such file or directory'),
        (lambda folder: folder, os.path.join('{instance}', 'machineRunSpeed.csv: No such file or directory')),
        (lambda folder: write(folder / 'a.fjs', '1 1\n1 1 1 x'), "{instance}, line 2: found 'x', expected an integer"),
        # the messages of numpy do not name a file
        (
            lambda folder: write(folder / 'a.fjs', f'1 1\n1 1 1 {10**400}'),
            '{instance}: int too ',
        ),
        (
            make_empty_csv_folder,
            os.path.join('{instance}', 'machineRunSpeed.csv cannot be read: No columns to parse from'),
        ),
        (lambda folder: make_empty_csv_folder(folder) / 'jobTasks.csv', '{instance} is only one table of an instance'),
    ],
    ids=[
        'missing file',
        'folder without csv files',
        'invalid fjs file',
        'number too large',
        'empty csv files',
        'csv file',
    ],
)
def test_instance_that_cannot_be_read(run, no_search, tmp_path, make_instance, message):
    instance = make_instance(tmp_path)
    gantt = tmp_path / 'new' / 'gantt.html'

    exit_code, stdout, stderr = run('solve', instance, '--gantt', gantt)

    assert (exit_code, stdout) == (1, '')
    assert stderr.startswith(f'jssp: error: {message.format(instance=instance)}')
    assert stderr.count('\n') == 1
    assert not gantt.parent.exists()


@pytest.mark.parametrize('option, name', [('--gantt', 'a.html'), ('--excel', 'a.xlsx'), ('--json', 'a.json')])
def test_output_that_cannot_be_written(run, no_search, tmp_path, option, name):
    # before the search, which can take hours
    path = tmp_path / name
    path.mkdir()

    exit_code, stdout, stderr = run('solve', MK01, option, path)

    assert (exit_code, stdout) == (1, '')
    assert stderr.startswith(f'jssp: error: cannot write {path}: ')
    assert stderr.count('\n') == 1


def test_check_of_the_outputs_leaves_files_alone(run, monkeypatch, tmp_path):
    old, new = write(tmp_path / 'old.json', 'something'), tmp_path / 'new.html'

    def fail(*_):
        raise _cli._CommandError('nothing found')

    monkeypatch.setattr(_cli, '_search', fail)
    assert run('solve', MK01, '--json', old, '--gantt', new) == (1, '', 'jssp: error: nothing found\n')

    assert old.read_text() == 'something'
    assert not new.exists()


def test_other_outputs_if_one_cannot_be_written_after_all(run, searches, tmp_path):
    gantt, result = tmp_path / 'gantt.html', tmp_path / 'result.json'

    # the schedule would go on after the last day that there is
    exit_code, stdout, stderr = run('solve', MK01, '--gantt', gantt, '--json', result, '--start-date', '9999-12-31')
    assert (exit_code, stderr.count('\n')) == (0, 0), 'a short schedule ends on the same day'

    long_instance = write(tmp_path / 'long.fjs', '1 1\n1 1 1 3000\n')
    gantt.unlink()
    exit_code, stdout, stderr = run(
        'solve', long_instance, '--gantt', gantt, '--json', result, '--start-date', '9999-12-31'
    )
    assert exit_code == 1
    assert stderr == f'jssp: error: cannot write {gantt}: date value out of range\n'
    assert stdout == f'makespan: 3000 minutes\nJSON file: {result}\n'
    assert json.loads(result.read_text())['makespan'] == 3000


def test_infeasible_instance(run, tmp_path):
    # the two tasks have to run on the same machine, and neither may follow the other
    write(tmp_path / 'machineRunSpeed.csv', 'Machine,RunSpeed\n0,1\n')
    write(tmp_path / 'jobTasks.csv', 'Job,Task,Sequence,Usable_Machines,Pieces\n0,0,0,[0],1\n1,0,0,[0],1\n')
    write(tmp_path / 'sequenceDependencyMatrix.csv', ',0_0,1_0\n0_0,-1,-1\n1_0,-1,-1\n')

    exit_code, stdout, stderr = run('solve', tmp_path)

    assert (exit_code, stdout) == (1, '')
    assert stderr.startswith('jssp: error: No feasible solution was found')
    assert stderr.count('\n') == 1


@pytest.mark.parametrize('algorithm', [[], ['--genetic-algorithm']], ids=['tabu search', 'genetic algorithm'])
def test_instance_with_a_single_operation(run, tmp_path, algorithm):
    instance = write(tmp_path / 'a.fjs', '1 1\n1 1 1 5\n')

    exit_code, stdout, stderr = run('solve', instance, *algorithm, '--iterations', 1)

    assert (exit_code, stderr) == (0, '')
    assert 'makespan: 5 minutes' in stdout


def test_stdout_that_nobody_reads():
    command = shutil.which('jssp', path=sysconfig.get_path('scripts'))
    arguments = [str(MK01), '--genetic-algorithm', '--iterations', '1', '--json', '-']
    with subprocess.Popen(
        [command, 'solve', *arguments], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    ) as process:
        process.stdout.close()
        stderr = process.stderr.read()
        process.wait(TIME_LIMIT)

    assert process.returncode == 1
    assert stderr.startswith('jssp: error: cannot write to stdout: ')
    assert stderr.count('\n') == 1


@pytest.mark.parametrize('name', ['stdout', 'stderr'])
def test_closed_stream(run, searches, monkeypatch, tmp_path, name):
    # Python sets it to None, e.g. for `jssp ... >&-`
    monkeypatch.setattr(sys, name, None)
    result = tmp_path / 'result.json'

    exit_code, stdout, stderr = run('solve', MK01, '--json', result)
    assert (exit_code, stderr) == (0, '')
    assert stdout.startswith('makespan: ') == (name == 'stderr')
    assert result.exists()

    if name == 'stderr':
        # the message does not go to stdout instead
        monkeypatch.setattr(sys, name, None)
        assert run('solve', tmp_path / 'missing.fjs') == (1, '', '')


def test_file_name_that_stdout_cannot_show(tmp_path):
    result = tmp_path / '\u0440\u0435\u0437\u0443\u043b\u044c\u0442\u0430\u0442.json'

    process = run_installed_command(
        *('solve', MK01, '--genetic-algorithm', '--iterations', 1, '--json', result),
        capture_output=True,
        env={**os.environ, 'PYTHONIOENCODING': 'ascii'},
    )

    assert (process.returncode, process.stderr) == (0, '')
    assert process.stdout.endswith('\\u0442.json\n')
    assert result.exists()


def run_script(tmp_path, source):
    script = write(tmp_path / 'script.py', source)
    # Returns when nobody has the other end of stdout and stderr any more. The worker processes have it too.
    return subprocess.run([sys.executable, script], capture_output=True, text=True, timeout=TIME_LIMIT)


@pytest.mark.parametrize('signal_name, exit_code', [('SIGINT', 130), ('SIGTERM', 143)])
def test_interrupted_search(tmp_path, signal_name, exit_code):
    # interrupt_main does what the signal does, but only to this process and not to its workers
    process = run_script(
        tmp_path,
        f"""
import _thread
import multiprocessing
import signal
import sys
import threading
import time

from JSSP._cli import main


def interrupt():
    while len(multiprocessing.active_children()) < 2:
        time.sleep(0.01)
    print('interrupted', flush=True)
    _thread.interrupt_main(signal.{signal_name})


if __name__ == '__main__':
    threading.Thread(target=interrupt, daemon=True).start()
    sys.exit(main(['solve', {str(MK01)!r}, '--processes', '2', '--time', '{TIME_LIMIT + 30}']))
""",
    )
    assert (process.returncode, process.stdout, process.stderr) == (exit_code, 'interrupted\n', '')


def test_ctrl_c_where_python_ignores_exceptions(tmp_path):
    # Python forks a process in such a place. A KeyboardInterrupt would get lost there and the search would go on.
    process = run_script(
        tmp_path,
        f"""
import signal
import sys

from JSSP import _cli


class Interrupts:
    def __del__(self):
        signal.raise_signal(signal.SIGINT)


def search(*_):
    Interrupts()
    print('the search goes on')


_cli._search = search
sys.exit(_cli.main(['solve', {str(MK01)!r}]))
""",
    )
    assert (process.returncode, process.stdout, process.stderr) == (130, '', '')


def test_convert(run, tmp_path):
    folder = tmp_path / 'csv'

    assert run('convert', MK01, folder) == (0, f'csv files: {folder}\n', '')

    names = ('sequenceDependencyMatrix.csv', 'machineRunSpeed.csv', 'jobTasks.csv')
    assert read_csv_instance(*(folder / name for name in names)).jobs == read_fjs_instance(MK01).jobs

    # setup times that somebody added are not overwritten
    setup_times = folder / 'sequenceDependencyMatrix.csv'
    with open(setup_times, newline='') as file:
        rows = list(csv.reader(file))
    rows[1][2] = '5'
    with open(setup_times, 'w', newline='') as file:
        csv.writer(file).writerows(rows)
    changed = setup_times.read_text()
    exit_code, _, stderr = run('convert', MK01, folder)
    assert (exit_code, stderr) == (
        1,
        f'jssp: error: {setup_times} exists already, delete it first or choose another folder\n',
    )
    assert setup_times.read_text() == changed


def test_convert_invalid_file(run, tmp_path):
    path = write(tmp_path / 'a.fjs', '1 1\n1 1 2 5\n')

    exit_code, stdout, stderr = run('convert', path, tmp_path / 'csv')

    assert (exit_code, stdout) == (1, '')
    assert stderr.startswith(f'jssp: error: {path}, line 2: ')
    assert not (tmp_path / 'csv').exists()

    message = f'jssp: error: {tmp_path} is a folder, expected a .fjs file\n'
    assert run('convert', tmp_path, tmp_path / 'csv') == (1, '', message)


def test_help_has_the_default_number_of_processes(run):
    default = inspect.signature(Solver.tabu_search_time).parameters['num_processes'].default

    _, stdout, _ = run('solve', '--help')

    assert re.search(rf'--processes N .*?\(default:\s+{default}\)', stdout, flags=re.DOTALL)


def test_version_and_module():
    installed = run_installed_command('--version', capture_output=True)
    module = subprocess.run(
        [sys.executable, '-m', 'JSSP', '--version'], capture_output=True, text=True, timeout=TIME_LIMIT
    )

    expected = (0, f'jssp {version("JSSP")}\n', '')
    assert (installed.returncode, installed.stdout, installed.stderr) == expected
    assert (module.returncode, module.stdout, module.stderr) == expected


@pytest.mark.parametrize('arguments', [['--help'], ['solve', '--help'], ['solve']], ids=' '.join)
def test_help_and_mistakes_import_nothing_heavy(arguments):
    # with this variable Python lists everything that is imported on stderr
    process = run_installed_command(*arguments, capture_output=True, env={**os.environ, 'PYTHONPROFILEIMPORTTIME': '1'})

    imported = {
        line.rsplit('|', 1)[1].strip() for line in process.stderr.splitlines() if line.startswith('import time:')
    }
    assert 'JSSP._cli' in imported
    assert not imported & {'numpy', 'pandas', 'plotly', 'xlsxwriter', 'jinja2', 'progressbar', 'JSSP.solver'}
