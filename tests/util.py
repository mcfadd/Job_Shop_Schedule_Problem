"""
Paths and instance lists that the tests share. Shared objects are fixtures, see conftest.py.
"""

from pathlib import Path

import pytest

project_root = Path(__file__).parent.parent
setup_times_example = project_root / 'data/setup_times_example'
fjs_data = project_root / 'data/fjs_data'

# Both lists are meant for `pytest.mark.parametrize('fjs_instance', ...)`. Their order must not depend on the file
# system or on a random choice, because all pytest-xdist workers have to collect the same tests in the same order.

all_fjs_instances = [
    pytest.param(path, id=path.stem) for path in sorted(fjs_data.rglob('*.fjs'), key=lambda path: path.name)
]

# For tests that take too long to run on every instance: 20 instances from all of the public sets, from the smallest
# (36 tasks) to the largest (387 tasks), with 1 to 6.7 usable machines per task on average.
sample_fjs_instances = [
    pytest.param(fjs_data / name.split('_')[0] / f'{name}.fjs', id=name)
    for name in (
        'Barnes_mt10x',
        'Barnes_setb4xyz',
        'Barnes_seti5c12',
        'Brandimarte_Mk01',
        'Brandimarte_Mk05',
        'Brandimarte_Mk10',
        'Dauzere_02a',
        'Dauzere_09a',
        'Dauzere_18a',
        'Hurink_edata_abz7',
        'Hurink_edata_mt06',
        'Hurink_rdata_car2',
        'Hurink_rdata_la16',
        'Hurink_rdata_la40',
        'Hurink_sdata_la01',
        'Hurink_sdata_mt20',
        'Hurink_sdata_orb10',
        'Hurink_vdata_abz9',
        'Hurink_vdata_la05',
        'Hurink_vdata_la27',
    )
]
