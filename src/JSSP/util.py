import copy
import heapq
import time
from collections.abc import Callable
from typing import Any, Generic, Protocol, TypeVar, cast

import numpy as np

from ._types import Seed


def get_seed_sequence(seed: Seed) -> np.random.SeedSequence:
    """
    Gets a SeedSequence for a seed parameter.

    The caller may spawn children from the result. A SeedSequence that is passed in is copied for that reason: spawning
    changes a SeedSequence, and the same seed has to give the same result when it is used again.

    :type seed: None | int | [int] | numpy.random.SeedSequence
    :param seed: seed of a search, None takes entropy from the operating system

    :rtype: numpy.random.SeedSequence
    :returns: a SeedSequence that nobody else has
    """
    if isinstance(seed, np.random.SeedSequence):
        return np.random.SeedSequence(
            seed.entropy,
            spawn_key=seed.spawn_key,
            pool_size=seed.pool_size,
            # its children are not handed out a second time, the caller may have given them to something else
            n_children_spawned=seed.n_children_spawned,
        )
    # A SeedSequence keeps the list it is made from, and the caller may go on to change that list.
    return np.random.SeedSequence(copy.deepcopy(seed))


def get_seed_to_repeat(seed_sequence: np.random.SeedSequence) -> Seed:
    """
    Gets a value for a seed parameter that stands for a SeedSequence as it is now.

    :type seed_sequence: numpy.random.SeedSequence
    :param seed_sequence: SeedSequence to describe

    :rtype: int | [int] | numpy.random.SeedSequence
    :returns: the entropy if that is all there is to the SeedSequence, which is easier to write down, else a copy
    """
    if seed_sequence.spawn_key == () and seed_sequence.n_children_spawned == 0 and seed_sequence.pool_size == 4:
        return seed_sequence.entropy
    return get_seed_sequence(seed_sequence)


def get_stop_condition(
    time_condition: bool, runtime: float | None, max_iterations: float | None
) -> Callable[[int], bool]:
    """
    Gets a function for checking the stopping condition of an optimization function.

    :type time_condition: bool
    :param time_condition: If True then runtime is used as the stopping condition

    :type runtime: float
    :param runtime: number of seconds that the optimization function should run for

    :type max_iterations: int
    :param max_iterations: maximum number of iterations that the optimization function should execute

    :rtype: function
    :return: function which returns True if the stopping condition is met
    """
    # only the one that time_condition asks for has to be a number
    if time_condition:
        stop_time = time.time() + cast(float, runtime)

        def stop_condition(iterations: int) -> bool:
            return time.time() >= stop_time
    else:
        limit = cast(float, max_iterations)

        def stop_condition(iterations: int) -> bool:
            return iterations >= limit

    return stop_condition


def check_include_plotlyjs(include_plotlyjs: object) -> None:
    """
    Checks the include_plotlyjs parameter of the functions that write html files.

    plotly also accepts False, which makes a file that shows nothing, and the address of another copy of plotly.js.

    :type include_plotlyjs: bool | str
    :param include_plotlyjs: value to check

    :returns: None

    :raise: ValueError if include_plotlyjs is not True, 'cdn' or 'directory'
    """
    if include_plotlyjs is not True and include_plotlyjs not in ('cdn', 'directory'):
        raise ValueError(
            "include_plotlyjs must be True (plotly.js is in the html file), 'cdn' (the html file loads it from the "
            "internet) or 'directory' (it is written once, to plotly.min.js next to the html file), "
            f'not {include_plotlyjs!r}'
        )


class _Comparable(Protocol):
    def __lt__(self, other: Any, /) -> bool: ...
    def __gt__(self, other: Any, /) -> bool: ...


_T = TypeVar('_T', bound=_Comparable)


class Heap(Generic[_T]):
    """
    Heap data structure.
    """

    def __init__(self, max_heap: bool = False) -> None:
        # the objects, or a MaxHeapObj for each of them
        self._heap: list[Any] = []
        self._is_max_heap = max_heap

    def push(self, obj: _T) -> None:
        if self._is_max_heap:
            heapq.heappush(self._heap, MaxHeapObj(obj))
        else:
            heapq.heappush(self._heap, obj)

    def pop(self) -> _T:
        obj: _T
        if self._is_max_heap:
            obj = heapq.heappop(self._heap).val
        else:
            obj = heapq.heappop(self._heap)
        return obj

    def __getitem__(self, i: int) -> _T:
        obj: _T = self._heap[i].val
        return obj

    def __len__(self) -> int:
        return len(self._heap)


class MaxHeapObj(Generic[_T]):
    """
    Wrapper class used for max heaps.
    """

    def __init__(self, val: _T) -> None:
        self.val = val

    def __lt__(self, other: 'MaxHeapObj[_T]') -> bool:
        return self.val > other.val
