import copy
import heapq
import time
from collections.abc import Callable
from typing import Any, Generic, Protocol, TypeVar, cast

import numpy as np

from ._types import AnyFloat, Seed


def get_seed_sequence(seed: Seed) -> np.random.SeedSequence:
    """
    Gets a SeedSequence for a seed parameter.

    The caller may spawn children from the result. A SeedSequence that is passed in is copied for that reason: spawning
    changes a SeedSequence, and the same seed has to give the same result when it is used again.

    :param seed: seed of a search, None takes entropy from the operating system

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

    :param seed_sequence: SeedSequence to describe

    :returns: the entropy if that is all there is to the SeedSequence, which is easier to write down, else a copy
    """
    if seed_sequence.spawn_key == () and seed_sequence.n_children_spawned == 0 and seed_sequence.pool_size == 4:
        return seed_sequence.entropy
    return get_seed_sequence(seed_sequence)


def check_stopping_condition(stopping_condition: AnyFloat, time_condition: bool) -> None:
    """
    Checks the runtime or the number of iterations of a search.

    :param stopping_condition: seconds or iterations
    :param time_condition: if true stopping_condition is a runtime, else a number of iterations

    :raise: ValueError if stopping_condition is negative or nan
    """
    # nan is not less than 0 either, and a search that waits for it never ends
    if not stopping_condition >= 0:
        name = 'runtime' if time_condition else 'iterations'
        raise ValueError(f'{name} must be 0 or more, not {stopping_condition}')


def get_stop_condition(
    time_condition: bool, runtime: AnyFloat | None, max_iterations: AnyFloat | None
) -> Callable[[int], bool]:
    """
    Gets a function for checking the stopping condition of an optimization function.

    :param time_condition: If True then runtime is used as the stopping condition
    :param runtime: number of seconds that the optimization function should run for, not used if time_condition is false
    :param max_iterations: maximum number of iterations that the optimization function should execute, not used if
        time_condition is true

    :returns: function which takes the number of iterations so far and returns True if the stopping condition is met
    """
    if time_condition:
        # float() because a float plus a np.float32 is a np.float32, which has only every 128th second
        stop_time = time.time() + float(cast(AnyFloat, runtime))

        def stop_condition(iterations: int) -> bool:
            return time.time() >= stop_time
    else:
        limit = cast(float, max_iterations)

        # bool() because a limit of numpy makes the comparison a numpy.bool
        def stop_condition(iterations: int) -> bool:
            return bool(iterations >= limit)

    return stop_condition


def check_include_plotlyjs(include_plotlyjs: object) -> None:
    """
    Checks the include_plotlyjs parameter of the functions that write html files.

    plotly also accepts False, which makes a file that shows nothing, and the address of another copy of plotly.js.

    :param include_plotlyjs: value to check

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
        obj: _T = self._heap[i].val if self._is_max_heap else self._heap[i]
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
