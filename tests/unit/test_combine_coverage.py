"""tools/combine_coverage.py, which puts the coverage data of many processes together, some of them killed"""

import shutil
import subprocess
import sys

import pytest

from tests.util import project_root

script = project_root / 'tools/combine_coverage.py'
if not script.exists():
    pytest.skip('the tests of a wheel run without the rest of the repository', allow_module_level=True)
CoverageData = pytest.importorskip('coverage', reason='needs the coverage extra').CoverageData


@pytest.fixture
def repository(tmp_path):
    """A repository with the script, one .py file and one .pyx file."""
    for folder in ('src', 'tools'):
        (tmp_path / folder).mkdir()
    shutil.copy(script, tmp_path / 'tools')
    (tmp_path / 'src/a.py').touch()
    (tmp_path / 'src/b.pyx').touch()
    (tmp_path / 'pyproject.toml').write_text('[tool.coverage.run]\nbranch = true\n')
    return tmp_path


def combine(repository):
    # In a process of its own: making a Coverage object ends the measurement of a pytest-xdist worker without a word.
    command = [sys.executable, repository / 'tools/combine_coverage.py']
    return subprocess.run(command, cwd=repository, capture_output=True, text=True, timeout=60)


def save_data(repository, suffix, files=('a.py', 'b.pyx'), tracer='Cython.Coverage.Plugin', line=1):
    """Saves what coverage saves when a process ends. Without a tracer it is as if the process was killed meanwhile."""
    path = repository / f'.coverage.{suffix}'
    data = CoverageData(basename=str(path))
    data.add_arcs({str(repository / 'src' / name): [(-1, line), (line, -1)] for name in files})
    if tracer is not None:
        data.add_file_tracers({str(repository / 'src' / name): tracer for name in files if name.endswith('.pyx')})
    data.close()
    return path


def combined_lines(repository, name):
    data = CoverageData(basename=str(repository / '.coverage'))
    data.read()
    lines = data.lines(str(repository / 'src' / name))
    data.close()
    return sorted(lines)


def test_puts_complete_files_together(repository):
    save_data(repository, 1, line=1)
    save_data(repository, 2, line=2)
    save_data(repository, 3, files=['a.py'], line=3)

    result = combine(repository)

    assert result.returncode == 0, result.stderr
    assert combined_lines(repository, 'a.py') == [1, 2, 3]
    assert combined_lines(repository, 'b.pyx') == [1, 2]
    assert list(repository.glob('.coverage.*')) == []


def test_leaves_out_what_a_killed_process_left_behind(repository):
    save_data(repository, 1, line=1)
    save_data(repository, 2, line=2, tracer=None)
    cut_off = save_data(repository, 3, line=3)
    cut_off.write_bytes(cut_off.read_bytes()[:20_000])

    result = combine(repository)

    assert result.returncode == 0, result.stderr
    assert combined_lines(repository, 'b.pyx') == [1]
    assert result.stdout.count('is incomplete') == 2
    assert list(repository.glob('.coverage.*')) == []


def test_fails_if_a_pyx_file_was_not_traced(repository):
    save_data(repository, 1, files=['a.py'])

    result = combine(repository)

    assert result.returncode == 1
    assert 'Not traced: b.pyx' in result.stderr
