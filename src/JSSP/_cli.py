"""
The command line interface: ``jssp``, or ``python -m JSSP``.

It only calls the public API. JSSP with everything it needs takes seconds to import, so the functions below import what
they use when they are called, and ``--help`` or a mistyped option is answered at once.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import json
import math
import multiprocessing
import os
import signal
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, NoReturn

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from types import FrameType

    from .data import Data
    from .solution import Solution

# the files that Data.convert_fjs_to_csv writes, in the order in which SpreadsheetData takes them
_CSV_FILES = ('sequenceDependencyMatrix.csv', 'machineRunSpeed.csv', 'jobTasks.csv')

_SOLVE_DESCRIPTION = """\
Searches for a schedule with a short makespan and prints the makespan.

INSTANCE is a .fjs file, or a folder with the files jobTasks.csv, machineRunSpeed.csv and, if there are setup
times, sequenceDependencyMatrix.csv.
"""

_SOLVE_EXAMPLES = """\
examples:
  jssp solve instance.fjs --time 60 --gantt gantt.html
  jssp solve folder_with_csv_files --excel schedule.xlsx --start-date 2027-01-04 --working-hours 08:00-20:00
  jssp solve instance.fjs --genetic-algorithm --iterations 100 --seed 1 --json -
"""


class _CommandError(Exception):
    """
    Raised if a command cannot do what it was asked for. The message is all that the user sees.
    """


class _ArgumentParser(argparse.ArgumentParser):
    """
    Parser with error messages of one line. The usage of argparse would hide them under a list of all options.
    """

    def error(self, message: str) -> NoReturn:
        self.exit(2, f'{self.prog}: error: {message} (see {self.prog} --help)\n')


class _VersionAction(argparse.Action):
    """
    Prints the version. Unlike the one of argparse it looks the version up when it is needed, which takes a while.
    """

    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: str | Sequence[Any] | None,
        option_string: str | None = None,
    ) -> NoReturn:
        print(f'jssp {_get_version()}')
        parser.exit()


def _get_version() -> str:
    from importlib.metadata import version

    return version('JSSP')


# The types of the arguments. argparse makes an ArgumentTypeError an error message that names the option.


def _seconds(text: str) -> float:
    try:
        seconds = float(text)
    except ValueError:
        seconds = math.nan
    if not 0 < seconds < math.inf:
        raise argparse.ArgumentTypeError(f'expected a number of seconds greater than 0, not {text}')
    return seconds


def _integer(minimum: int) -> Callable[[str], int]:
    def convert(text: str) -> int:
        number: int | None
        try:
            number = int(text)
        except ValueError:
            number = None
        if number is None or number < minimum:
            raise argparse.ArgumentTypeError(f'expected an integer that is at least {minimum}, not {text}')
        return number

    return convert


def _file(suffix: str, or_stdout: bool = False) -> Callable[[str], Path | str]:
    # The functions that write the files replace another extension without saying so. Being strict also rules out that an
    # output overwrites the instance or another output.
    def convert(text: str) -> Path | str:
        if or_stdout and text == '-':
            return text
        path = Path(text)
        if path.suffix != suffix:
            expected = f'a file name that ends with {suffix}{", or - for stdout" if or_stdout else ""}'
            raise argparse.ArgumentTypeError(f'expected {expected}, not {text}')
        return path

    return convert


def _date(text: str) -> datetime.date:
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f'expected a date like 2027-01-04, not {text}') from None


def _working_hours(text: str) -> tuple[datetime.time, datetime.time]:
    try:
        start, end = (datetime.datetime.strptime(time, '%H:%M').time() for time in text.split('-'))
    except ValueError:
        raise argparse.ArgumentTypeError(f'expected a start and an end like 08:00-20:00, not {text}') from None
    return start, end


def _get_parser() -> argparse.ArgumentParser:
    """
    Gets the parser of the command line.

    :rtype: ArgumentParser
    :returns: parser whose result has the function to call as run
    """
    # an abbreviation in a script would stop working when a new option starts with the same letters
    parser = _ArgumentParser(
        prog='jssp', description='Solves job shop schedule problems, see jssp solve --help.', allow_abbrev=False
    )
    parser.add_argument('--version', action=_VersionAction, nargs=0, help='print the version and exit')
    commands = parser.add_subparsers(title='commands', metavar='COMMAND', dest='command', required=True)

    solve = commands.add_parser(
        'solve',
        help='search for a good schedule for an instance',
        description=_SOLVE_DESCRIPTION,
        epilog=_SOLVE_EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )
    solve.set_defaults(run=_solve, error=solve.error)
    solve.add_argument('instance', metavar='INSTANCE', type=Path, help='.fjs file, or folder with csv files')

    search = solve.add_argument_group('search')
    algorithm = search.add_mutually_exclusive_group()
    algorithm.add_argument(
        '--tabu-search',
        dest='algorithm',
        action='store_const',
        const='tabu-search',
        default='tabu-search',
        help='run parallel tabu searches, this is the default',
    )
    algorithm.add_argument(
        '--genetic-algorithm',
        dest='algorithm',
        action='store_const',
        const='genetic-algorithm',
        help='run the genetic algorithm instead, which uses one process',
    )
    budget = search.add_mutually_exclusive_group()
    budget.add_argument(
        '--time', metavar='SECONDS', type=_seconds, default=30.0, help='how long to search (default: 30)'
    )
    budget.add_argument(
        '--iterations',
        metavar='N',
        type=_integer(1),
        help='stop after N iterations of every tabu search, or N generations, instead of after a time',
    )
    search.add_argument(
        '--processes',
        metavar='N',
        type=_integer(1),
        help='number of parallel tabu searches, each in a process of its own (default: 4)',
    )
    search.add_argument(
        '--seed',
        metavar='N',
        type=_integer(0),
        help='seed of the random numbers. The same seed, --iterations and --processes repeat a run. With --time a run '
        'does not repeat, because how far it gets depends on the machine.',
    )

    output = solve.add_argument_group('output')
    output.add_argument('--gantt', metavar='FILE.html', type=_file('.html'), help='write a gantt chart')
    output.add_argument(
        '--gantt-cdn',
        action='store_true',
        help='make the file of the gantt chart small. It then loads plotly.js (almost 5 MB) from the internet whenever it '
        'is opened. Without this option it has everything inside.',
    )
    output.add_argument('--excel', metavar='FILE.xlsx', type=_file('.xlsx'), help='write the schedule as an Excel file')
    output.add_argument(
        '--json',
        metavar='FILE.json',
        type=_file('.json', or_stdout=True),
        help='write the result, with the start and the end of every operation, as JSON. With - it goes to stdout, in place '
        'of the summary.',
    )
    output.add_argument(
        '--start-date',
        metavar='DATE',
        type=_date,
        help='first day in the gantt chart and the Excel file, e.g. 2027-01-04 (default: today)',
    )
    output.add_argument(
        '--working-hours',
        metavar='HH:MM-HH:MM',
        type=_working_hours,
        help='working hours of every day in the gantt chart and the Excel file. The schedule usually takes longer than the '
        'makespan then. (default: around the clock, from 08:00 on the first day)',
    )
    output.add_argument('--quiet', action='store_true', help='print only errors, and the output of --json -')

    convert = commands.add_parser(
        'convert',
        help='convert a .fjs file to csv files',
        description=f'Converts a .fjs file to {", ".join(_CSV_FILES)}, e.g. to add setup times to it.',
        allow_abbrev=False,
    )
    convert.set_defaults(run=_convert)
    convert.add_argument('instance', metavar='INSTANCE', type=Path, help='.fjs file')
    convert.add_argument('folder', metavar='FOLDER', type=Path, help='folder for the csv files, is created if needed')
    return parser


def _get_message(exception: Exception) -> str:
    """
    Gets a message for the user from an exception, without a line break and an error number.
    """
    if isinstance(exception, OSError) and exception.filename and exception.strerror:
        return f'{exception.filename}: {exception.strerror}'
    return ' '.join(str(exception).splitlines())


def _print_error(message: str | Exception) -> None:
    print(f'jssp: error: {message}', file=sys.stderr)


def _print_result(text: str) -> None:
    """
    Prints to stdout.

    :raise: _CommandError if that fails, e.g. because the program that reads it has exited: ``jssp ... | head -1``
    """
    try:
        print(text, flush=True)
    except OSError as e:
        # The text is still in the buffer. Python would try to write it again when it exits, and complain.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        raise _CommandError(f'cannot write to stdout: {e.strerror}') from e


def _read_instance(path: Path, quiet: bool) -> Data:
    """
    Reads the instance.

    :type path: Path
    :param path: .fjs file or folder with csv files

    :type quiet: bool
    :param quiet: if false a note tells that there are no setup times in the folder

    :rtype: Data
    :returns: the instance

    :raise: _CommandError if it cannot be read
    """
    from .data import FJSData, SpreadsheetData

    if path.suffix.lower() in ('.csv', '.xlsx') and not path.is_dir():
        raise _CommandError(f'{path} is only one table of an instance, expected the folder with the csv files')
    try:
        if not path.is_dir():
            return FJSData(path)

        setup_times, machine_speeds, job_tasks = (path / name for name in _CSV_FILES)
        has_setup_times = setup_times.exists()
        data = SpreadsheetData(setup_times if has_setup_times else None, machine_speeds, job_tasks)
    # the last two are for numbers that are too large, e.g. the number of machines
    except (OSError, ValueError, OverflowError, MemoryError) as e:
        message = _get_message(e)
        # the messages of pandas and numpy do not say which file they are about
        raise _CommandError(message if str(path) in message else f'{path}: {message}') from e

    if not has_setup_times and not quiet:
        print(f'jssp: note: there is no {setup_times}, so all setup times are 0', file=sys.stderr)
    return data


def _check_writable(path: Path) -> None:
    """
    Checks that a file can be written, because after a long search is a bad time to find out that it cannot.

    :raise: _CommandError if it cannot be written
    """
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        is_new = not os.path.lexists(path)
        # the only reliable way to find out, e.g. nobody else can write a file that is open in Excel on Windows
        with open(path, 'ab'):
            pass
        if is_new:
            path.unlink()
    except OSError as e:
        raise _CommandError(f'cannot write {path}: {e.strerror}') from e


def _search(data: Data, args: argparse.Namespace, seed: int) -> tuple[Solution, int]:
    """
    Runs the algorithm. All parameters that have no option are left to the defaults of the solver.

    :rtype: (Solution, int)
    :returns: the best solution, and the number of processes that searched for it
    """
    from .exception import InfeasibleSolutionException, TabuSearchWorkerException
    from .solver import Solver

    solver = Solver(data)
    parameters: dict[str, Any] = {'seed': seed}
    if args.processes is not None:
        parameters['num_processes'] = args.processes
    if args.iterations is None:
        parameters['progress_bar'] = not args.quiet and sys.stderr.isatty()

    try:
        if args.algorithm == 'tabu-search':
            if args.iterations is None:
                solution = solver.tabu_search_time(args.time, **parameters)
            else:
                solution = solver.tabu_search_iter(args.iterations, **parameters)
            return solution, len(solver.ts_agent_list)

        if args.iterations is None:
            return solver.genetic_algorithm_time(args.time, **parameters), 1
        return solver.genetic_algorithm_iter(args.iterations, **parameters), 1
    except TabuSearchWorkerException as e:
        # with all of its lines, because they are the traceback of the worker
        raise _CommandError(str(e)) from e
    except (InfeasibleSolutionException, ValueError, OSError) as e:
        # a ValueError means that the algorithm cannot handle the instance, an OSError that a process could not be started
        raise _CommandError(_get_message(e)) from e


def _get_json(solution: Solution, args: argparse.Namespace, seed: int, processes: int) -> str:
    """
    Gets the result as JSON text.

    The times are minutes from the start of the schedule. Working hours are left out, like in the makespan.
    """
    machine_free = [0.0] * solution.data.total_number_of_machines
    operations = []
    for operation, sequence in zip(
        solution.get_operation_list_for_machine(continuous=True), solution.operation_2d_array[:, 2], strict=True
    ):
        machine = int(operation.machine)
        start = machine_free[machine] + operation.wait
        # added up in the same order as the makespan, so that the last end is the makespan to the last digit
        machine_free[machine] += operation.runtime + operation.wait + operation.setup
        operations.append(
            {
                'job': int(operation.job_id),
                'task': int(operation.task_id),
                'sequence': int(sequence),
                'machine': machine,
                'start': start,
                'setup_end': start + operation.setup,
                'end': machine_free[machine],
            }
        )

    result = {
        'jssp_version': _get_version(),
        'instance': str(args.instance),
        'algorithm': args.algorithm,
        'parameters': {
            'time': args.time if args.iterations is None else None,
            'iterations': args.iterations,
            'processes': processes,
        },
        'seed': seed,
        'makespan': float(solution.makespan),
        'operations': operations,
    }
    return json.dumps(result, indent=2)


def _solve(args: argparse.Namespace) -> int:
    """
    Runs ``jssp solve``.
    """
    if args.processes is not None and args.algorithm != 'tabu-search':
        args.error('--processes is only for --tabu-search')
    if args.gantt_cdn and args.gantt is None:
        args.error('--gantt-cdn needs --gantt')
    if (args.start_date or args.working_hours) and args.gantt is None and args.excel is None:
        args.error(f'{"--start-date" if args.start_date else "--working-hours"} needs --gantt or --excel')

    from xlsxwriter.exceptions import XlsxWriterException

    data = _read_instance(args.instance, args.quiet)
    for path in (args.gantt, args.excel, args.json):
        if isinstance(path, Path):
            _check_writable(path)

    seed = args.seed
    if seed is None:
        import secrets

        # drawn here and not by the solver, whose seeds have 39 digits and do not repeat every run that got none
        seed = secrets.randbits(32)
    solution, processes = _search(data, args, seed)

    outputs = _get_outputs(solution, args, seed, processes)
    summary = [f'makespan: {round(float(solution.makespan), 2):.15g} minutes']
    if args.iterations is not None:
        summary.append(f'seed: {seed} (--seed {seed} repeats this run)')

    exit_code = 0
    for name, path, write in outputs:
        try:
            write()
        # an OverflowError is a date after the year 9999
        except (OSError, OverflowError, XlsxWriterException) as e:
            # go on, the other files may be fine
            _print_error(f'cannot write {path}: {getattr(e, "strerror", None) or e}')
            exit_code = 1
        else:
            summary.append(f'{name}: {path}')

    if not args.quiet and args.json != '-':
        _print_result('\n'.join(summary))
    return exit_code


def _get_outputs(
    solution: Solution, args: argparse.Namespace, seed: int, processes: int
) -> list[tuple[str, Path | str, Callable[[], None]]]:
    """
    Gets what has to be written.

    :rtype: [(str, Path | str, function)]
    :returns: for each output what it is, where it goes and the function that writes it
    """
    calendar: dict[str, Any] = {'start_date': args.start_date, 'continuous': args.working_hours is None}
    if args.working_hours is not None:
        calendar['start_time'], calendar['end_time'] = args.working_hours

    def write_gantt_chart() -> None:
        solution.create_gantt_chart_html_file(
            args.gantt,
            title=args.instance.resolve().name,
            include_plotlyjs='cdn' if args.gantt_cdn else True,
            **calendar,
        )

    def write_json() -> None:
        text = _get_json(solution, args, seed, processes)
        if args.json == '-':
            _print_result(text)
        else:
            args.json.write_text(text + '\n', encoding='utf-8')

    outputs = [
        ('gantt chart', args.gantt, write_gantt_chart),
        ('Excel file', args.excel, lambda: solution.create_schedule_xlsx_file(args.excel, **calendar)),
        ('JSON file', args.json, write_json),
    ]
    return [output for output in outputs if output[1] is not None]


def _convert(args: argparse.Namespace) -> int:
    """
    Runs ``jssp convert``.
    """
    from .data import Data

    if args.instance.is_dir():
        # Windows would say that the permission is denied
        raise _CommandError(f'{args.instance} is a folder, expected a .fjs file')
    for name in _CSV_FILES:
        if (args.folder / name).exists():
            # setup times that were filled in by hand would be gone
            raise _CommandError(f'{args.folder / name} exists already, delete it first or choose another folder')
    try:
        Data.convert_fjs_to_csv(args.instance, args.folder)
    except (OSError, ValueError) as e:
        raise _CommandError(_get_message(e)) from e
    _print_result(f'csv files: {args.folder}')
    return 0


def _stop(signal_number: int, _: FrameType | None) -> NoReturn:
    """
    Handles Ctrl-C and SIGTERM: kills the worker processes and exits.

    It does not raise an exception like the handler of Python does for Ctrl-C, because that can get lost. Python ignores
    exceptions in some places, e.g. while it forks a process, and the search would go on.
    """
    for process in multiprocessing.active_children():
        # it may be gone already
        with contextlib.suppress(OSError):
            process.kill()
    if sys.stderr.isatty():
        os.write(sys.stderr.fileno(), b'\n')  # the progress bar leaves the cursor at its end
    os._exit(128 + signal_number)


def main(argv: Sequence[str] | None = None) -> int:
    """
    Runs the command line interface.

    :type argv: [str]
    :param argv: arguments, None takes those of the process

    :rtype: int
    :returns: exit code, 0 or, if the command failed, 1. A mistake in the arguments exits with the code 2, Ctrl-C with 130.
    """
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    for name in ('stdout', 'stderr'):
        if getattr(sys, name) is None:
            # Python was started without it, e.g. by `jssp ... >&-`
            setattr(sys, name, open(os.devnull, 'w'))
    args = _get_parser().parse_args(argv)
    # a file name with a character that stdout cannot show is no reason to fail
    sys.stdout.reconfigure(errors='backslashreplace')  # type: ignore[union-attr]

    try:
        exit_code: int = args.run(args)
        return exit_code
    except _CommandError as e:
        _print_error(e)
        return 1
