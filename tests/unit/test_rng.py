"""The random number generator of the searches: numbers that are made from the bits of a numpy bit generator."""

import pickle
from collections import Counter

import numpy as np
import pytest

from JSSP._rng import Rng
from JSSP.util import get_seed_sequence, get_seed_to_repeat


def raw_integers(seed, n):
    """The 64-bit integers that the bit generator of Rng(seed) hands out, read by way of numpy."""
    return [int(value) for value in np.random.PCG64(seed).random_raw(n)]


def test_random_is_the_upper_53_bits():
    rng = Rng(11)

    assert [rng.random() for _ in range(100)] == [(raw >> 11) / 2**53 for raw in raw_integers(11, 100)]


@pytest.mark.parametrize('bits', [1, 3, 8, 31, 32])
def test_below_a_power_of_two_is_the_upper_bits(bits):
    rng = Rng(12)

    assert [rng.below(2**bits) for _ in range(100)] == [raw >> (64 - bits) for raw in raw_integers(12, 100)]


# For 3 * 2^30 one number out of four is rejected. Otherwise every third result would be twice as likely as the others.
@pytest.mark.parametrize('n', [3, 6, 10, 222, 3 * 2**30, 2**32 - 5, 2**32 + 1, 2**62 + 12345])
def test_below_follows_the_documented_method(n):
    """
    Lemire's method on the upper 32 bits of a random integer, and a bit mask with rejection for n over 2^32.
    """
    raws = iter(raw_integers(13, 10_000))

    def expected():
        if n <= 2**32:
            while True:
                product = (next(raws) >> 32) * n
                if product % 2**32 >= 2**32 % n:
                    return product >> 32
        mask = 2 ** n.bit_length() - 1
        while True:
            value = next(raws) & mask
            if value < n:
                return value

    rng = Rng(13)
    assert [rng.below(n) for _ in range(2000)] == [expected() for _ in range(2000)]


def test_below_has_every_value_about_equally_often():
    # Not a matter of luck: the seed is fixed, and numpy guarantees the stream of a bit generator.
    rng = Rng(14)

    counts = Counter(rng.below(6) for _ in range(60_000))

    assert sorted(counts) == [0, 1, 2, 3, 4, 5]
    assert all(9_700 < count < 10_300 for count in counts.values())


PINNED_BELOW_100 = [17, 63, 46, 37, 35, 79, 90, 17]
PINNED_RANDOM = '0x1.4e39cf45b7876p-1'
PINNED_SAMPLE = [2, 9, 1, 7]
PINNED_CHOICE = 'f'


def test_pinned_numbers():
    """What a seed gives must not change with the platform or the version of numpy."""
    rng = Rng(2026)

    assert [rng.below(100) for _ in range(8)] == PINNED_BELOW_100
    assert rng.random().hex() == PINNED_RANDOM
    assert rng.sample(10, 4) == PINNED_SAMPLE
    assert rng.choice('abcdefg') == PINNED_CHOICE


@pytest.mark.parametrize('n', [0, -1])
def test_below_needs_a_positive_number(n):
    with pytest.raises(ValueError, match='empty range'):
        Rng(1).below(n)


def test_choice():
    rng, same = Rng(15), Rng(15)

    assert [rng.choice([5, 6, 7]) for _ in range(50)] == [[5, 6, 7][same.below(3)] for _ in range(50)]
    with pytest.raises(ValueError):
        rng.choice([])


def test_sample_has_different_numbers_in_random_order():
    rng = Rng(16)

    samples = [rng.sample(5, 3) for _ in range(600)]

    assert all(len(set(sample)) == 3 and set(sample) <= set(range(5)) for sample in samples)
    # all 60 ordered selections of 3 out of 5 turn up (fixed seed)
    assert len({tuple(sample) for sample in samples}) == 60
    assert sorted(rng.sample(7, 7)) == list(range(7))
    assert rng.sample(7, 0) == []


@pytest.mark.parametrize('n, k', [(3, 4), (3, -1), (0, 1)])
def test_sample_needs_enough_numbers(n, k):
    with pytest.raises(ValueError, match='different numbers'):
        Rng(1).sample(n, k)


def test_same_seed_same_numbers():
    assert [Rng(17).below(1000) for _ in range(3)] == [Rng(17).below(1000) for _ in range(3)]
    assert Rng([1, 2]).below(10**9) == Rng(np.random.SeedSequence([1, 2])).below(10**9)
    assert Rng(17).below(10**9) != Rng(18).below(10**9)


def test_without_a_seed_two_generators_differ():
    # 2^-62 is the chance that they agree
    assert Rng().below(2**62) != Rng().below(2**62)


def test_pickle_goes_on_where_the_generator_is():
    rng = Rng(19)
    rng.below(10)

    copy = pickle.loads(pickle.dumps(rng))

    assert [copy.below(1000) for _ in range(20)] == [rng.below(1000) for _ in range(20)]


def test_seed_sequence_is_not_changed():
    seed_sequence = np.random.SeedSequence(20)

    Rng(seed_sequence)
    copy = get_seed_sequence(seed_sequence)
    copy.spawn(3)

    assert seed_sequence.n_children_spawned == 0
    assert copy is not seed_sequence
    assert copy.entropy == 20


def test_children_of_the_caller_are_not_handed_out_again():
    seed_sequence = np.random.SeedSequence(21, spawn_key=(4,))
    children = seed_sequence.spawn(2)

    child = get_seed_sequence(seed_sequence).spawn(1)[0]

    assert child.spawn_key == (4, 2)
    assert child.spawn_key not in [c.spawn_key for c in children]
    assert child.entropy == 21


@pytest.mark.parametrize('seed', [22, [1, 2, 3]])
def test_seed_to_repeat_is_the_entropy(seed):
    assert get_seed_to_repeat(get_seed_sequence(seed)) == seed


def test_seed_to_repeat_of_fresh_entropy():
    seed_sequence = get_seed_sequence(None)

    seed = get_seed_to_repeat(seed_sequence)

    assert isinstance(seed, int)
    assert get_seed_sequence(seed).generate_state(4).tolist() == seed_sequence.generate_state(4).tolist()


def test_seed_to_repeat_keeps_what_the_entropy_does_not_say():
    seed_sequence = np.random.SeedSequence(23, spawn_key=(1, 2))

    seed = get_seed_to_repeat(seed_sequence)

    assert seed is not seed_sequence
    assert seed.spawn_key == (1, 2)
    assert seed.generate_state(4).tolist() == seed_sequence.generate_state(4).tolist()
