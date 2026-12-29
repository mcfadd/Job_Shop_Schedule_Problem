from cpython.pycapsule cimport PyCapsule_GetPointer, PyCapsule_IsValid

import numpy as np


cdef class Rng:
    """
    Random number generator of one search, one solution factory or one worker process.

    It draws from a PCG64 bit generator of numpy that it owns, and leaves the global states of random and numpy.random
    alone. It is not safe to use from two threads at once.

    :type seed: None | int | [int] | numpy.random.SeedSequence
    :param seed: seed of the bit generator, None takes entropy from the operating system. A SeedSequence is not changed.
        A numpy.random.BitGenerator is used as it is.
    """

    def __cinit__(self, seed=None):
        if isinstance(seed, np.random.BitGenerator):
            self.bit_generator = seed
        else:
            self.bit_generator = np.random.PCG64(seed)

        capsule = self.bit_generator.capsule
        if not PyCapsule_IsValid(capsule, 'BitGenerator'):
            raise ValueError('the bit generator has no capsule named BitGenerator')
        self.bitgen = <bitgen_t *> PyCapsule_GetPointer(capsule, 'BitGenerator')

    def __reduce__(self):
        # the bit generator is pickled with its state, so the copy goes on where this one is
        return Rng, (self.bit_generator,)

    cpdef double random(self):
        """
        Returns a float that is uniformly distributed in [0, 1).
        """
        return random_double(self.bitgen)

    cpdef Py_ssize_t below(self, Py_ssize_t n) except -1:
        """
        Returns an int that is uniformly distributed in [0, n).

        :raise: ValueError if n is not positive
        """
        if n <= 0:
            raise ValueError(f'cannot choose from an empty range (n = {n})')
        return random_below(self.bitgen, n)

    def choice(self, sequence):
        """
        Returns an element of a non-empty sequence, each with the same probability.
        """
        return sequence[self.below(len(sequence))]

    cpdef list sample(self, Py_ssize_t n, Py_ssize_t k):
        """
        Returns k different ints below n in random order. Every such selection has the same probability.

        :raise: ValueError if k is negative or greater than n
        """
        if k < 0 or k > n:
            raise ValueError(f'cannot choose {k} different numbers below {n}')

        # A shuffle of range(n) that stops after k steps. Only the positions that were swapped are kept.
        cdef dict swapped = {}
        cdef list result = []
        cdef Py_ssize_t i, j
        for i in range(k):
            j = i + <Py_ssize_t> random_below(self.bitgen, n - i)
            result.append(swapped.get(j, j))
            swapped[j] = swapped.get(i, i)
        return result
