from typing import SupportsIndex

import numpy as np
import numpy.typing as npt

from .._rng import Rng
from .._types import AnyFloat, FloatArray, IntcArray
from ..data import Data

class CriticalPathSearch:
    def __init__(
        self,
        data: Data,
        operation_2d_array: npt.NDArray[np.integer],
        rng: Rng,
        num_solutions: SupportsIndex,
        tabu_list_size: SupportsIndex,
        neighborhood_size: SupportsIndex,
        probability_change_machine: AnyFloat,
        reset_threshold: SupportsIndex,
        count_tabu_moves: bool = False,
    ) -> None: ...
    @property
    def n(self) -> int: ...
    @property
    def n_machines(self) -> int: ...
    @property
    def n_groups(self) -> int: ...
    def run(
        self,
        iterations: SupportsIndex,
        makespans: FloatArray | None = None,
        evaluations: IntcArray | None = None,
        tabu_moves: IntcArray | None = None,
    ) -> None: ...
    @property
    def iterations(self) -> int: ...
    @property
    def makespan(self) -> float: ...
    @property
    def best_makespan(self) -> float: ...
    @property
    def best_iteration(self) -> int: ...
    def operations(self) -> IntcArray: ...
    def solutions(self) -> list[tuple[float, IntcArray, bool]]: ...
    def machine_sequences(self) -> list[list[int]]: ...
    def insertions_of(self, op: SupportsIndex) -> dict[tuple[int, int], tuple[float, float]] | None: ...
