import re
import tomllib
from pathlib import Path

import pytest

README = Path(__file__).parents[2] / 'README.md'


@pytest.mark.skipif(not README.exists(), reason='the tests of a wheel run without the rest of the repository')
def test_readme_has_the_threshold_that_ci_enforces():
    config = tomllib.loads(README.with_name('pyproject.toml').read_text(encoding='utf-8'))

    numbers = re.findall(r'cover at least (\d+)% of the code', README.read_text(encoding='utf-8'))

    assert numbers == [str(config['tool']['coverage']['report']['fail_under'])]
