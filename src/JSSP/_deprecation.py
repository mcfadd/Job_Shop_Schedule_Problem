"""
Keeps the old getters working, e.g. ``task.get_job_id()``, which were replaced by properties, e.g. ``task.job_id``.
"""

import warnings


def deprecated_getter(prop):
    """
    Makes the old getter of a property. It is called get_ and then the name of the property.

    :type prop: property
    :param prop: property that replaced the getter

    :rtype: function
    :returns: method that gives a DeprecationWarning and returns the value of the property
    """
    class_name, name = prop.fget.__qualname__.rsplit('.', 1)

    def getter(self):
        warnings.warn(
            f'{class_name}.get_{name}() is deprecated, use the property {name}', DeprecationWarning, stacklevel=2
        )
        if getattr(type(self), getter.__name__) is getter:
            return getattr(self, name)
        # A subclass overrides this method and called it with super(). Its property calls the override, see below.
        return prop.fget(self)

    getter.__name__ = f'get_{name}'
    getter.__qualname__ = f'{class_name}.get_{name}'
    getter.__module__ = prop.fget.__module__
    getter.__doc__ = f'Deprecated, use the property {name}.'
    getter.replaced_by = name
    return getter


class HasDeprecatedGetters:
    """
    Base class for classes with deprecated getters.

    JSSP itself reads the properties. If a subclass overrides an old getter but not the property, the property of the
    subclass returns what the override returns, so that JSSP still uses it.
    """

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)

        def find(name):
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
