"""
Compares the .pyi files with the compiled modules that they describe. mypy believes the .pyi files, it never sees the
modules, so nobody would notice that one of them is out of date.

Only names and default values are compared, and not those of a constructor: a compiled class has no signature.
"""

import ast
import importlib
import inspect
from pathlib import Path

import pytest

import JSSP

PACKAGE = Path(JSSP.__file__).parent
MODULES = [
    'JSSP._rng',
    'JSSP.genetic_algorithm._ga_helpers',
    'JSSP.solution._makespan',
    'JSSP.tabu_search._critical_path',
]


def get_stub(module_name):
    path = PACKAGE.parent.joinpath(*module_name.split('.')).with_suffix('.pyi')
    return ast.parse(path.read_text(encoding='utf-8'))


def get_public_names(node):
    """The public functions and classes in a stub, or the public methods and properties of a class in it."""
    definitions = [child for child in node.body if isinstance(child, (ast.FunctionDef, ast.ClassDef))]
    return {child.name: child for child in definitions if not child.name.startswith('_')}


def get_parameters(function):
    """The names of the parameters, and whether they have a default value."""
    arguments = function.args
    names = [argument.arg for argument in arguments.posonlyargs + arguments.args]
    without_default = len(names) - len(arguments.defaults)
    return [(name, i >= without_default) for i, name in enumerate(names)]


def check_function(function, stub):
    parameters = inspect.signature(function).parameters.values()
    assert get_parameters(stub) == [
        (parameter.name, parameter.default is not parameter.empty) for parameter in parameters
    ]


def test_every_stub_is_checked_and_installed():
    stubs = [path.relative_to(PACKAGE.parent).with_suffix('') for path in PACKAGE.rglob('*.pyi')]
    assert sorted('.'.join(path.parts) for path in stubs) == MODULES


def test_type_checkers_of_other_projects_use_the_annotations():
    # they look for this file, see PEP 561, and without it they ignore the annotations
    assert (PACKAGE / 'py.typed').is_file()


@pytest.mark.parametrize('module_name', MODULES)
def test_stub_has_what_the_module_has(module_name):
    module = importlib.import_module(module_name)
    stub = get_public_names(get_stub(module_name))

    defined_here = {name for name, value in vars(module).items() if getattr(value, '__module__', None) == module_name}
    assert set(stub) == {name for name in defined_here if not name.startswith('_')}

    for name, definition in stub.items():
        if isinstance(definition, ast.FunctionDef):
            check_function(getattr(module, name), definition)
            continue

        cls = getattr(module, name)
        members = get_public_names(definition)
        assert set(members) == {member for member in vars(cls) if not member.startswith('_')}
        for member, member_definition in members.items():
            is_property = any(ast.unparse(decorator) == 'property' for decorator in member_definition.decorator_list)
            assert is_property != callable(getattr(cls, member))
            if not is_property:
                check_function(getattr(cls, member), member_definition)
