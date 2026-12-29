from .._rng import Rng
from .._types import AnyFloat, IntcArray
from ..solution import Solution

def children_resemble_own_parents(
    parent1: Solution,
    parent2: Solution,
    child1: Solution,
    child2: Solution,
    dependency_matrix_index_encoding: IntcArray,
) -> bool: ...
def crossover(
    parent1: Solution,
    parent2: Solution,
    probability_mutate: AnyFloat,
    dependency_matrix_index_encoding: IntcArray,
    rng: Rng | None = None,
) -> Solution: ...
