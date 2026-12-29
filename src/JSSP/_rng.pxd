# Random numbers for the search algorithms, drawn directly from a bit generator of numpy.
#
# A numpy bit generator hands out a PyCapsule named "BitGenerator" with a pointer to the struct below. Its layout is that
# of numpy/random/bitgen.h, which has not changed since numpy 1.17. It is declared here instead of cimported, so that
# building JSSP does not need the headers of numpy.
#
# Only next_uint64 is used. The numbers are made from its bits here, so they do not depend on how a version of numpy
# does that.
from libc.stdint cimport uint32_t, uint64_t


cdef struct bitgen_t:
    void *state
    uint64_t (*next_uint64)(void *state) noexcept nogil
    uint32_t (*next_uint32)(void *state) noexcept nogil
    double (*next_double)(void *state) noexcept nogil
    uint64_t (*next_raw)(void *state) noexcept nogil


cdef inline double random_double(bitgen_t *bitgen) noexcept nogil:
    """
    Returns a double that is uniformly distributed in [0, 1): the upper 53 bits of a random integer times 2^-53.
    """
    return (bitgen.next_uint64(bitgen.state) >> 11) * (1.0 / 9007199254740992.0)


cdef inline uint64_t random_below(bitgen_t *bitgen, uint64_t n) noexcept nogil:
    """
    Returns an integer that is uniformly distributed in [0, n). n must not be 0.

    Up to 2^32 this is the multiplication method of Lemire ("Fast Random Integer Generation in an Interval", 2019) on
    the upper 32 bits of a random integer. It has no bias, because the values that would make some results more likely
    than others are drawn again.
    """
    cdef uint64_t product, threshold, mask, value
    if n <= 0x100000000ULL:
        product = (bitgen.next_uint64(bitgen.state) >> 32) * n
        if <uint32_t> product < n:
            # 2^32 mod n, the number of values that are too many for n equally large groups
            threshold = (0x100000000ULL - n) % n
            while <uint32_t> product < threshold:
                product = (bitgen.next_uint64(bitgen.state) >> 32) * n
        return product >> 32

    # larger than anything JSSP draws: the smallest bit mask that covers n - 1, and again until the value is below n
    mask = n - 1
    mask |= mask >> 1
    mask |= mask >> 2
    mask |= mask >> 4
    mask |= mask >> 8
    mask |= mask >> 16
    mask |= mask >> 32
    value = bitgen.next_uint64(bitgen.state) & mask
    while value >= n:
        value = bitgen.next_uint64(bitgen.state) & mask
    return value


cdef class Rng:
    cdef readonly object bit_generator
    cdef bitgen_t *bitgen

    cpdef double random(self)
    cpdef Py_ssize_t below(self, Py_ssize_t n) except -1
    cpdef list sample(self, Py_ssize_t n, Py_ssize_t k)
