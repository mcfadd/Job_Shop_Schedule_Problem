"""
Names for types that several modules use in their signatures.

A signature says what a function accepts and really returns, also if that is a numpy scalar.
"""

from collections.abc import Sequence
from os import PathLike
from typing import Literal, TypeAlias

import numpy as np
import numpy.typing as npt

StrPath: TypeAlias = str | PathLike[str]

# An id from a matrix or from a Solution is a numpy integer, which is not an int for a type checker.
AnyInt: TypeAlias = int | np.integer

# A number that a search is given, e.g. a runtime or a probability. float includes int and np.float64 for a type checker,
# but not the other numbers of numpy.
AnyFloat: TypeAlias = float | np.floating | np.integer

# the type that a parameter had before it was deprecated, so that code that still passes it is not a type error
DeprecatedFloat: TypeAlias = AnyFloat

# the matrices of an instance and the operations of a solution, the compiled code takes no other types
IntcArray: TypeAlias = npt.NDArray[np.intc]
FloatArray: TypeAlias = npt.NDArray[np.float64]

# what numpy makes a SeedSequence from, or a SeedSequence. None takes entropy from the operating system.
Seed: TypeAlias = (
    AnyInt | Sequence[int] | Sequence[np.integer] | npt.NDArray[np.integer] | np.random.SeedSequence | None
)

# where a html file gets plotly.js from, see util.check_include_plotlyjs
IncludePlotlyjs: TypeAlias = Literal[True, 'cdn', 'directory']
