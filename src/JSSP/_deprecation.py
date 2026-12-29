"""
Keeps the old getters working, e.g. ``task.get_job_id()``, which were replaced by properties, e.g. ``task.job_id``.
"""

import functools
import warnings
from collections.abc import Callable
from typing import Any, TypeVar

_T = TypeVar('_T')


# Called in the body of a class, where mypy takes a property for the function that it is made from. That is the second
# type of the parameter, it is never passed.
def deprecated_getter(prop: property | Callable[[Any], _T]) -> Callable[[Any], _T]:
    """
    Makes the old getter of a property. It is called get_ and then the name of the property.

    :type prop: property
    :param prop: property that replaced the getter

    :rtype: function
    :returns: method that gives a DeprecationWarning and returns the value of the property
    """
    assert isinstance(prop, property) and prop.fget is not None
    get_value = prop.fget
    class_name, name = get_value.__qualname__.rsplit('.', 1)

    def getter(self: Any) -> Any:
        warnings.warn(
            f'{class_name}.get_{name}() is deprecated, use the property {name}', DeprecationWarning, stacklevel=2
        )
        if getattr(type(self), getter.__name__) is getter:
            return getattr(self, name)
        # A subclass overrides this method and called it with super(). Its property calls the override, see below.
        return get_value(self)

    # with the annotations, so that help() and Sphinx show what the getter returns
    functools.update_wrapper(getter, get_value)
    getter.__name__ = f'get_{name}'
    getter.__qualname__ = f'{class_name}.get_{name}'
    getter.__doc__ = f'Deprecated, use the property {name}.'
    getter.replaced_by = name  # type: ignore[attr-defined]
    return getter


class HasDeprecatedGetters:
    """
    Base class for classes with deprecated getters.

    JSSP itself reads the properties. If a subclass overrides an old getter but not the property, the property of the
    subclass returns what the override returns, so that JSSP still uses it.
    """

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)

        def find(name: str) -> int:
            # position of the class that has the attribute, which can also be a mixin
            return next(i for i, base in enumerate(cls.__mro__) if name in vars(base))

        for base in cls.__mro__[1:]:
            for old_name, method in vars(base).items():
                name = getattr(method, 'replaced_by', None)
                # a mock has every attribute, but this one is not a string
                if isinstance(name, str) and find(old_name) < find(name):
                    warnings.warn(
                        f'{cls.__qualname__} overrides {old_name}(), which is deprecated, override the property {name}',
                        DeprecationWarning,
                        stacklevel=2,
                    )
                    override = vars(cls.__mro__[find(old_name)])[old_name]
                    # the setter stays, if there is one
                    setattr(cls, name, vars(base)[name].getter(override))
