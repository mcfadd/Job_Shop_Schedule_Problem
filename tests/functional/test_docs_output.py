"""
tools/make_docs_output.py, which makes the example output in docs/_static. It runs here with short searches.
"""

import datetime
import re
import subprocess
import sys
import zipfile

from tests.util import project_root

IMAGE = 'gantt_chart.png'
REPORT = [
    'ga_gantt_chart.html',
    'ga_makespans.html',
    'ga_schedule.xlsx',
    'index.html',
    'neighborhood_sizes.html',
    'tabu_list_sizes.html',
    'ts_gantt_chart.html',
    'ts_makespans.html',
    'ts_schedule.xlsx',
]
FILES = {IMAGE, 'Schedule.xlsx', 'schedule_beginning.csv', *(f'example_benchmark/{name}' for name in REPORT)}


def find_files(folder):
    return {path.relative_to(folder).as_posix() for path in folder.rglob('*') if path.is_file()}


def check_that_nothing_changes_with_every_run(folder, files):
    texts = {name: (folder / name).read_bytes().decode() for name in files if not name.endswith(('.png', '.xlsx'))}
    assert [name for name, text in texts.items() if '\r' in text] == []
    for name in files:
        if name.endswith('.xlsx'):
            with zipfile.ZipFile(folder / name) as archive:
                texts |= {f'{name}/{member}': archive.read(member).decode() for member in archive.namelist()}
                created = re.findall('W3CDTF">(.*?)<', archive.read('docProps/core.xml').decode())
            assert set(created) == {'2026-01-05T00:00:00Z'}, name

    for name, text in texts.items():
        assert str(datetime.date.today()) not in text, name
        # the random ids of plotly
        assert not re.search(r'[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}', text), name
    # so the schedules start on the fixed day
    for name in ('ts_gantt_chart.html', 'ga_gantt_chart.html', 'ts_schedule.xlsx', 'ga_schedule.xlsx'):
        path = f'example_benchmark/{name}' + ('/xl/sharedStrings.xml' if name.endswith('.xlsx') else '')
        assert '2026-01-05' in texts[path], name


def check_beginning_of_schedule(path):
    lines = path.read_text(encoding='utf-8').splitlines()
    assert lines[0] == 'Machine 0,,,Machine 1,,'
    assert lines[2] == 'Job_Task,Start,End,Job_Task,Start,End'
    assert len(lines) == 15
    time = r'2026-01-\d\d \d\d:\d\d:\d\d'
    for setup, run in zip(lines[3::2], lines[4::2], strict=True):
        assert re.fullmatch(rf'(\d+_\d+ setup,{time},{time},?){{2}}', setup)
        assert re.fullmatch(rf'(\d+_\d+ run,{time},{time},?){{2}}', run)


def test_script(tmp_path):
    folder = tmp_path / 'new folder'
    command = [sys.executable, project_root / 'tools/make_docs_output.py', '--output-dir', folder]

    process = subprocess.run(
        # Without the image also if Chrome is installed. On a busy machine kaleido 1.5 failed to close it now and then,
        # and the script did not end.
        [*command, '--no-image', '--iterations', '20'],
        capture_output=True,
        text=True,
        timeout=300,
    )

    assert process.returncode == 0, process.stderr
    files = find_files(folder)
    assert files == FILES - {IMAGE}
    # every page with plotly.js in it would have more than 4 MB
    assert sum((folder / name).stat().st_size for name in files) < 1_000_000
    check_that_nothing_changes_with_every_run(folder, files)
    check_beginning_of_schedule(folder / 'schedule_beginning.csv')


def test_docs_show_the_output_of_the_script():
    assert find_files(project_root / 'docs/_static') == FILES

    sources = [project_root / 'README.md', *(project_root / 'docs').glob('*.rst')]
    links = {link for path in sources for link in re.findall(r'\b_static/([\w./-]*\w)', path.read_text('utf-8'))}
    assert links == {IMAGE, 'Schedule.xlsx', 'schedule_beginning.csv', 'example_benchmark/index.html'}
