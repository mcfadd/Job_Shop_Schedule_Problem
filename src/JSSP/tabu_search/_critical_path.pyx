# cython: language_level=3, boundscheck=False, wraparound=False, cdivision=True, initializedcheck=False, nonecheck=False
"""
Tabu search that moves operations of a critical path, the core of TabuSearchAgent.

A solution is the machine of every operation plus the order of the operations on every machine. A move takes an
operation of a critical path out of its machine sequence and puts it back at another position of the same or of
another machine. A move is not valued by building the schedule: the longest path through the moved operation follows
in O(1) from the heads and tails of the schedule without that operation.

The model is the one of `solution/_makespan.pyx`: sequence dependent setup times (row = operation, column = the
operation before it on the machine, -1 = forbidden), and tasks of a job that share a sequence number.

Vocabulary
    op          index of a task, `job_task_index_matrix[job, task]`
    group       all ops of one job with the same sequence number; the groups of a job form a chain, and every op of a
                group waits for all ops of the group before
    head r      start of the setup of an op = max(end of its machine predecessor, end of the previous group)
    duration d  setup after the machine predecessor + processing time on the chosen machine
    tail q      longest path from the end of an op to the end of the schedule
    critical    r + d + q = makespan

Where it comes from. The neighborhood follows M. Mastrolilli and L. M. Gambardella, "Effective neighbourhood functions
for the flexible job shop problem", Journal of Scheduling 3(1):3-20, 2000, as later works describe it: an operation of
one critical path is taken out and put back, on any of its machines, at a place inside an interval that has a best
place of that machine, and the pair of operation and machine becomes tabu. Valuing a move by a longest path from heads
and tails goes back to E. Taillard, "Parallel taboo search techniques for the job shop scheduling problem", ORSA
Journal on Computing 6(2):108-117, 1994. The value of a move as it is computed here, the exact test for cycles, the
tabu tenure, and the handling of setup times, forbidden pairs and shared sequence numbers are JSSP's own.
"""

from libc.stdint cimport uint64_t

import numpy as np

from .._rng cimport Rng, bitgen_t, random_below, random_double

# two times are equal if they differ by less than this share of the makespan, they are sums of doubles
cdef double EPS = 1e-9

# the tabu tenure is tabu_list_size times 1, 2, ..., TENURE_STAGES, see CriticalPathSearch.iterate
cdef int TENURE_STAGES = 3


cdef inline uint64_t mix(uint64_t x) noexcept nogil:
    # finalizer of splitmix64
    x ^= x >> 30
    x *= 0xBF58476D1CE4E5B9ULL
    x ^= x >> 27
    x *= 0x94D049BB133111EBULL
    return x ^ (x >> 31)


cdef class CriticalPathSearch:
    """
    One tabu search. run() makes a number of iterations and can be called again; what the search does depends on the
    total number of iterations only, not on how they are split into calls.

    :type data: Data
    :param data: JSSP instance data

    :type operation_2d_array: nparray
    :param operation_2d_array: feasible operation list of the initial solution

    :type rng: Rng
    :param rng: random number generator of the search

    :type num_solutions: int
    :param num_solutions: number of best solutions to keep

    :type tabu_list_size: int
    :param tabu_list_size: tabu tenure in iterations

    :type neighborhood_size: int
    :param neighborhood_size: most evaluations per iteration

    :type probability_change_machine: float
    :param probability_change_machine: probability that another machine of an operation is looked at

    :type reset_threshold: int
    :param reset_threshold: iterations without a new best solution after which the tabu tenure grows

    :type count_tabu_moves: bool
    :param count_tabu_moves: if true run() can report how many moves are tabu

    The parameters are those of TabuSearchAgent, which checks them.
    """
    cdef readonly int n, n_machines, n_groups
    cdef int dedupe, budget, tenure, reset_threshold, failed
    cdef double probability_change_machine
    cdef Rng rng
    cdef bitgen_t *bitgen
    # static data
    cdef const double[:, ::1] P
    cdef const int[:, ::1] S
    cdef int[:, ::1] rows
    cdef int[::1] grp, gprev, gnext, gstart, gmem, ustart, ulist
    # solution
    cdef int[::1] mach, mp, ms, mfirst, mlast
    cdef uint64_t hash
    # heads, tails and topological order of the solution
    cdef int[::1] topo, indeg, gleft, path
    cdef double[::1] r, d, end, q, gend, gtail
    cdef double cmax
    # the same for the schedule without one operation
    cdef double[::1] r2, d2, q2, gend2, gtail2
    cdef signed char[::1] desc, anc, gdesc, ganc
    cdef double cmax2
    # insertions of the operation that was taken out
    cdef int[::1] c_k, c_x
    cdef double[::1] c_est, c_bound
    # state of the search
    cdef long long it, stagnation, best_it
    cdef double best
    cdef long long[::1] tabu_until
    cdef int[::1] tabu_moves
    cdef int n_tabu_moves, count_tabu_moves, evaluations
    # the best solutions: machine and machine predecessor of every op. The last row is a spare one.
    cdef int capacity, n_pool, worst
    cdef int[:, ::1] pool_mach, pool_mp
    cdef double[::1] pool_value
    cdef uint64_t[::1] pool_hash
    cdef long long[::1] pool_found

    def __init__(self, data, operation_2d_array, Rng rng not None, int num_solutions, int tabu_list_size,
                 int neighborhood_size, double probability_change_machine, int reset_threshold, count_tabu_moves=False):
        ops = np.ascontiguousarray(operation_2d_array, dtype=np.intc)
        cdef const int[:, ::1] operations = ops
        cdef const int[:, ::1] index = np.ascontiguousarray(data.job_task_index_matrix, dtype=np.intc)
        self.P = np.ascontiguousarray(data.task_processing_times_matrix, dtype=np.float64)
        self.S = np.ascontiguousarray(data.sequence_dependency_matrix, dtype=np.intc)
        cdef int n = self.P.shape[0], m = self.P.shape[1], row, i, k
        if ops.ndim != 2 or ops.shape[0] != n or ops.shape[1] != 4:
            raise ValueError(f'the initial solution has to have {n} operations of 4 numbers, not {ops.shape}')
        # an op that is missing would leave its row in rows uninitialized
        if np.any(ops[:, :2] < 0) \
                or not np.array_equal(np.sort(np.asarray(index)[ops[:, 0], ops[:, 1]]), np.arange(n)):
            raise ValueError('the initial solution has to have every operation exactly once')
        self.n = n
        self.n_machines = m
        self.rng = rng
        self.bitgen = rng.bitgen
        # an operation that is taken out and one position for it
        self.budget = max(neighborhood_size, 2)
        self.tenure = tabu_list_size
        self.probability_change_machine = probability_change_machine
        self.reset_threshold = reset_threshold
        # Without setup times all positions where neither neighbor matters give the same makespan, one is enough.
        self.dedupe = 0 if np.any(self.S) else 1

        # job, task and sequence of every op
        rows = np.empty((n, 3), dtype=np.intc)
        rows[np.asarray(index)[ops[:, 0], ops[:, 1]]] = ops[:, :3]
        self.rows = rows
        # groups are numbered job by job in the order of the sequence numbers
        keys, grp = np.unique(rows[:, [0, 2]], axis=0, return_inverse=True)
        grp = grp.reshape(-1)
        g = keys.shape[0]
        same_job = keys[1:, 0] == keys[:-1, 0]
        gprev = np.full(g, -1, dtype=np.intc)
        gprev[1:][same_job] = np.arange(g - 1, dtype=np.intc)[same_job]
        gnext = np.full(g, -1, dtype=np.intc)
        gnext[:-1][same_job] = np.arange(1, g, dtype=np.intc)[same_job]
        self.n_groups = g
        self.grp = grp.astype(np.intc)
        self.gprev = gprev
        self.gnext = gnext
        self.gmem = np.argsort(grp, kind='stable').astype(np.intc)
        self.gstart = np.concatenate(([0], np.cumsum(np.bincount(grp, minlength=g)))).astype(np.intc)
        usable = np.asarray(self.P) >= 0
        self.ulist = np.nonzero(usable)[1].astype(np.intc)
        self.ustart = np.concatenate(([0], np.cumsum(usable.sum(axis=1)))).astype(np.intc)

        self.mach, self.mp, self.ms = (np.zeros(n, dtype=np.intc) for _ in range(3))
        self.topo, self.indeg, self.path = (np.zeros(n, dtype=np.intc) for _ in range(3))
        self.mfirst, self.mlast = np.zeros(m, dtype=np.intc), np.zeros(m, dtype=np.intc)
        self.gleft = np.zeros(g, dtype=np.intc)
        self.r, self.d, self.end, self.q = (np.zeros(n) for _ in range(4))
        self.r2, self.d2, self.q2 = (np.zeros(n) for _ in range(3))
        self.gend, self.gtail, self.gend2, self.gtail2 = (np.zeros(g) for _ in range(4))
        self.desc, self.anc = np.zeros(n, dtype=np.int8), np.zeros(n, dtype=np.int8)
        self.gdesc, self.ganc = np.zeros(g, dtype=np.int8), np.zeros(g, dtype=np.int8)
        # an op has at most one position after every other op and one at the front of every machine
        self.c_k, self.c_x = np.zeros(n + m, dtype=np.intc), np.zeros(n + m, dtype=np.intc)
        self.c_est, self.c_bound = np.zeros(n + m), np.zeros(n + m)
        self.tabu_until = np.zeros(n * m, dtype=np.int64)
        self.count_tabu_moves = 1 if count_tabu_moves else 0
        self.tabu_moves = np.zeros(n * m if count_tabu_moves else 1, dtype=np.intc)
        self.n_tabu_moves = 0
        self.capacity = num_solutions
        self.pool_mach = np.zeros((num_solutions + 1, n), dtype=np.intc)
        self.pool_mp = np.zeros((num_solutions + 1, n), dtype=np.intc)
        self.pool_value = np.zeros(num_solutions + 1)
        self.pool_hash = np.zeros(num_solutions + 1, dtype=np.uint64)
        self.pool_found = np.zeros(num_solutions + 1, dtype=np.int64)

        # the initial solution
        for row in range(n):
            i = index[operations[row, 0], operations[row, 1]]
            k = operations[row, 3]
            if k < 0 or k >= m or self.P[i, k] < 0:
                raise ValueError(f'the initial solution has task {operations[row, 1]} of job {operations[row, 0]} '
                                 f'on machine {k}, which it cannot use')
            self.pool_mach[0, i] = k
        for k in range(m):
            self.mlast[k] = -1
        for row in range(n):
            i = index[operations[row, 0], operations[row, 1]]
            k = operations[row, 3]
            self.pool_mp[0, i] = self.mlast[k]
            self.mlast[k] = i
        self.load(0)
        if not self.forward():
            raise ValueError('the initial solution is infeasible')
        self.backward()
        self.it = 0
        self.stagnation = 0
        self.failed = 0
        self.evaluations = 0
        self.best = self.cmax
        self.best_it = -1
        self.pool_value[0] = self.cmax
        self.pool_hash[0] = self.hash
        self.pool_found[0] = -1
        self.n_pool = 1
        self.worst = 0

    # ------------------------------------------------------------------ solution

    cdef inline uint64_t key(self, int i) noexcept nogil:
        """Hash of the machine and the machine predecessor of op i. The hash of a solution is the xor of them."""
        return mix((<uint64_t> i * (self.n + 1) + (self.mp[i] + 1)) * self.n_machines + self.mach[i])

    cdef void load(self, int slot) noexcept nogil:
        """Makes row slot of the pool the current solution. Heads and tails are not computed."""
        cdef int i, k, u
        self.hash = 0
        for k in range(self.n_machines):
            self.mfirst[k] = -1
            self.mlast[k] = -1
        for i in range(self.n):
            self.mach[i] = self.pool_mach[slot, i]
            self.mp[i] = self.pool_mp[slot, i]
            self.ms[i] = -1
        for i in range(self.n):
            u = self.mp[i]
            if u >= 0:
                self.ms[u] = i
            else:
                self.mfirst[self.mach[i]] = i
            self.hash ^= self.key(i)
        for i in range(self.n):
            if self.ms[i] < 0:
                self.mlast[self.mach[i]] = i

    cdef void store(self, int slot) noexcept nogil:
        self.pool_mach[slot, :] = self.mach
        self.pool_mp[slot, :] = self.mp
        self.pool_value[slot] = self.cmax
        self.pool_hash[slot] = self.hash
        self.pool_found[slot] = self.it

    cdef void remember(self) noexcept nogil:
        """
        Keeps the current solution if it is one of the best that the search has seen and not among them already.

        Two solutions are the same if every op has the same machine and the same machine predecessor. That is the
        same schedule, also where the operation lists differ.
        """
        cdef int j, i, slot
        if self.n_pool == self.capacity and not self.cmax < self.pool_value[self.worst]:
            return
        for j in range(self.n_pool):
            if self.pool_hash[j] == self.hash:
                for i in range(self.n):
                    if self.pool_mach[j, i] != self.mach[i] or self.pool_mp[j, i] != self.mp[i]:
                        break
                else:
                    return
        if self.n_pool < self.capacity:
            slot = self.n_pool
            self.n_pool += 1
        else:
            slot = self.worst
        self.store(slot)
        # of equally bad solutions the one that was found last goes first
        self.worst = 0
        for j in range(1, self.n_pool):
            if self.pool_value[j] >= self.pool_value[self.worst]:
                self.worst = j

    cdef void move(self, int v, int k, int x) noexcept nogil:
        """Takes v out of its machine sequence and puts it on machine k directly after x (x = -1: first)."""
        cdef int u = self.mp[v], z = self.ms[v], old = self.mach[v], y
        self.hash ^= self.key(v)
        if z >= 0:
            self.hash ^= self.key(z)
        if u >= 0:
            self.ms[u] = z
        else:
            self.mfirst[old] = z
        if z >= 0:
            self.mp[z] = u
            self.hash ^= self.key(z)
        else:
            self.mlast[old] = u
        if x >= 0:
            y = self.ms[x]
            self.ms[x] = v
        else:
            y = self.mfirst[k]
            self.mfirst[k] = v
        self.mp[v] = x
        self.ms[v] = y
        self.mach[v] = k
        if y >= 0:
            self.hash ^= self.key(y)
            self.mp[y] = v
            self.hash ^= self.key(y)
        else:
            self.mlast[k] = v
        self.hash ^= self.key(v)

    # ------------------------------------------------------------------ heads and tails

    cdef int forward(self) noexcept nogil:
        """
        Heads, durations, ends, the topological order and the makespan of the current solution (Kahn's algorithm).

        The end of an op is added up in the order in which compute_machine_makespans adds, so that the makespan is the
        same double as the one of the Solution that is made from the result.

        :returns: 1, or 0 if the solution has a cycle or uses a forbidden setup
        """
        cdef int i, g, pg, ng, u, w, j, head = 0, tail = 0, setup
        cdef double job_ready, machine_free, wait, e
        self.cmax = 0
        for g in range(self.n_groups):
            self.gleft[g] = self.gstart[g + 1] - self.gstart[g]
            self.gend[g] = 0
        for i in range(self.n):
            self.indeg[i] = (1 if self.mp[i] >= 0 else 0) + (1 if self.gprev[self.grp[i]] >= 0 else 0)
            if self.indeg[i] == 0:
                self.topo[tail] = i
                tail += 1
        while head < tail:
            i = self.topo[head]
            head += 1
            g = self.grp[i]
            pg = self.gprev[g]
            job_ready = self.gend[pg] if pg >= 0 else 0
            u = self.mp[i]
            if u >= 0:
                setup = self.S[i, u]
                if setup < 0:
                    return 0
                machine_free = self.end[u]
            else:
                setup = 0
                machine_free = 0
            if job_ready <= machine_free:
                wait = 0
                self.r[i] = machine_free
            else:
                wait = job_ready - machine_free
                self.r[i] = job_ready
            self.d[i] = setup + self.P[i, self.mach[i]]
            e = machine_free + (self.P[i, self.mach[i]] + wait + setup)
            self.end[i] = e
            if e > self.gend[g]:
                self.gend[g] = e
            if e > self.cmax:
                self.cmax = e
            self.gleft[g] -= 1
            if self.gleft[g] == 0:
                ng = self.gnext[g]
                if ng >= 0:
                    # gend is the end of all ops of the job up to this group, as the job's end is in _makespan.pyx
                    self.gend[ng] = self.gend[g]
                    for j in range(self.gstart[ng], self.gstart[ng + 1]):
                        w = self.gmem[j]
                        self.indeg[w] -= 1
                        if self.indeg[w] == 0:
                            self.topo[tail] = w
                            tail += 1
            w = self.ms[i]
            if w >= 0:
                self.indeg[w] -= 1
                if self.indeg[w] == 0:
                    self.topo[tail] = w
                    tail += 1
        return 1 if tail == self.n else 0

    cdef void backward(self) noexcept nogil:
        """Tails of the current solution. Needs the topological order and the durations of forward()."""
        cdef int pos, i, g, ng, w
        cdef double qj, qm, t
        for g in range(self.n_groups):
            self.gtail[g] = 0
        for pos in range(self.n - 1, -1, -1):
            i = self.topo[pos]
            g = self.grp[i]
            ng = self.gnext[g]
            qj = self.gtail[ng] if ng >= 0 else 0
            w = self.ms[i]
            qm = self.d[w] + self.q[w] if w >= 0 else 0
            self.q[i] = qj if qj > qm else qm
            t = self.d[i] + self.q[i]
            if t > self.gtail[g]:
                self.gtail[g] = t

    cdef int without(self, int v) noexcept nogil:
        """
        Heads, tails and reachability in the schedule without v: the machine predecessor of v is followed directly by
        its machine successor, and v is left as an op without duration that only waits for its job.

        desc[i] is set if i has to come after v (there is a path from v to i), anc[i] if it has to come before v.
        The topological order of the current solution is also one of the schedule without v.

        :returns: 1, or 0 if the two machine neighbors of v must not follow each other, so that v cannot move
        """
        cdef int pos, i, g, pg, ng, u, w
        cdef double rj, rm, e, qj, qm, t
        cdef int vu = self.mp[v], vz = self.ms[v]
        if vu >= 0 and vz >= 0 and self.S[vz, vu] < 0:
            return 0
        self.cmax2 = 0
        for g in range(self.n_groups):
            self.gend2[g] = 0
            self.gtail2[g] = 0
            self.gdesc[g] = 0
            self.ganc[g] = 0
        for pos in range(self.n):
            i = self.topo[pos]
            g = self.grp[i]
            pg = self.gprev[g]
            rj = self.gend2[pg] if pg >= 0 else 0
            if i == v:
                self.r2[i] = rj
                self.d2[i] = 0
                self.desc[i] = 1
                self.gdesc[g] = 1
                if rj > self.gend2[g]:
                    self.gend2[g] = rj
                continue
            u = self.mp[i]
            if u == v:
                u = vu
            if u >= 0:
                rm = self.r2[u] + self.d2[u]
                self.d2[i] = self.S[i, u] + self.P[i, self.mach[i]]
                self.desc[i] = 1 if (self.desc[u] or (pg >= 0 and self.gdesc[pg])) else 0
            else:
                rm = 0
                self.d2[i] = self.P[i, self.mach[i]]
                self.desc[i] = 1 if (pg >= 0 and self.gdesc[pg]) else 0
            if self.desc[i]:
                self.gdesc[g] = 1
            self.r2[i] = rj if rj > rm else rm
            e = self.r2[i] + self.d2[i]
            if e > self.gend2[g]:
                self.gend2[g] = e
            if e > self.cmax2:
                self.cmax2 = e
        for pos in range(self.n - 1, -1, -1):
            i = self.topo[pos]
            g = self.grp[i]
            ng = self.gnext[g]
            qj = self.gtail2[ng] if ng >= 0 else 0
            if i == v:
                self.q2[i] = qj
                self.anc[i] = 1
                self.ganc[g] = 1
                if qj > self.gtail2[g]:
                    self.gtail2[g] = qj
                continue
            w = self.ms[i]
            if w == v:
                w = vz
            if w >= 0:
                qm = self.d2[w] + self.q2[w]
                self.anc[i] = 1 if (self.anc[w] or (ng >= 0 and self.ganc[ng])) else 0
            else:
                qm = 0
                self.anc[i] = 1 if (ng >= 0 and self.ganc[ng]) else 0
            if self.anc[i]:
                self.ganc[g] = 1
            self.q2[i] = qj if qj > qm else qm
            t = self.d2[i] + self.q2[i]
            if t > self.gtail2[g]:
                self.gtail2[g] = t
        return 1

    # ------------------------------------------------------------------ neighborhood

    cdef int insertions(self, int v, int everything, int limit) noexcept nogil:
        """
        Lists positions for v in c_k (machine), c_x (op after which v goes, -1 = first), c_est and c_bound.
        without(v) has to be called before. The position where v is now is left out.

        A position is feasible if it closes no cycle and makes no forbidden pair. v between x and y closes a cycle if
        and only if x has to come after v or y before it, which desc and anc say exactly. Along a machine desc only
        changes from 0 to 1, so the scan of a machine ends at the first x with desc.

        c_est is the longest path through v after the move, or through the op after v if that waits for its job and
        only its setup time changes. Every other path is a path of the schedule without v, so c_bound = max(c_est,
        makespan without v) is the makespan after the move if there are no setup times, and an estimate if there are:
        the new setup time of the op after v also moves paths that reach it through its job.

        :param everything: 0 = another machine than its own only with probability_change_machine, and on a machine
            only the positions after the ops that end before v can start and have a longer way to the end of the
            schedule than v, and before the ops that end later and have a shorter way. That is the interval of
            Mastrolilli and Gambardella, who prove that it has a best position of the machine; with setup times it is
            only a filter, and if they leave it empty all positions are taken;
            1 = every feasible position on every usable machine, or on its own if probability_change_machine is 0
        :param limit: most positions to list
        :returns: number of positions listed
        """
        cdef int g = self.grp[v], pg = self.gprev[g], ng = self.gnext[g]
        cdef double rj = self.gend2[pg] if pg >= 0 else 0
        cdef double qj = self.gtail2[ng] if ng >= 0 else 0
        cdef double tolerance = EPS * (self.cmax if self.cmax > 1 else 1)
        cdef int cur = self.mach[v], vu = self.mp[v]
        cdef int j, k, x, y, w, index, lo, hi, count = 0, free_done, sx, sy, is_free
        cdef double pv, rv, qv, est, other, rx, ty
        if limit > self.c_k.shape[0]:
            limit = self.c_k.shape[0]
        if limit <= 0:
            return 0
        for j in range(self.ustart[v], self.ustart[v + 1]):
            k = self.ulist[j]
            if k != cur:
                if not everything and random_double(self.bitgen) >= self.probability_change_machine:
                    continue
                if self.probability_change_machine == 0:
                    continue
            pv = self.P[v, k]
            # positions are numbered by the number of ops of machine k (without v) before v
            lo = 0
            hi = self.n
            if not everything:
                index = 0
                w = self.mfirst[k]
                while w >= 0:
                    if w != v:
                        rx = self.r2[w] + self.d2[w]
                        ty = self.d2[w] + self.q2[w]
                        if rx <= rj + tolerance and ty > qj + tolerance:
                            lo = index + 1
                        elif rx > rj + tolerance and ty <= qj + tolerance and hi == self.n:
                            hi = index
                        index += 1
                    w = self.ms[w]
                if lo > hi:
                    lo = 0
                    hi = self.n
            free_done = 0
            index = 0
            x = -1
            y = self.mfirst[k]
            if y == v:
                y = self.ms[y]
            while True:
                # v between x and y
                if x >= 0 and self.desc[x]:
                    break
                if index > hi:
                    break
                if index >= lo and not (y >= 0 and self.anc[y]) and not (k == cur and x == vu):
                    sx = self.S[v, x] if x >= 0 else 0
                    sy = self.S[y, v] if y >= 0 else 0
                    if sx >= 0 and sy >= 0:
                        rv = rj
                        is_free = 1
                        if x >= 0:
                            rx = self.r2[x] + self.d2[x]
                            if rx > rv:
                                rv = rx
                                is_free = 0
                        qv = qj
                        other = 0
                        if y >= 0:
                            ty = sy + self.P[y, k] + self.q2[y]
                            if ty > qv:
                                qv = ty
                                is_free = 0
                            if self.gprev[self.grp[y]] >= 0:
                                other = self.gend2[self.gprev[self.grp[y]]] + ty
                        est = rv + sx + pv + qv
                        if other > est:
                            est = other
                        if not (is_free and free_done and self.dedupe and not everything):
                            if is_free:
                                free_done = 1
                            self.c_k[count] = k
                            self.c_x[count] = x
                            self.c_est[count] = est
                            self.c_bound[count] = est if est > self.cmax2 else self.cmax2
                            count += 1
                            if count >= limit:
                                return count
                if y < 0:
                    break
                x = y
                y = self.ms[y]
                if y == v:
                    y = self.ms[y]
                index += 1
        return count

    cdef int critical_path(self) noexcept nogil:
        """
        Writes the ops of one critical path, a random one, to self.path.

        :returns: number of ops on the path
        """
        cdef double tolerance = EPS * (self.cmax if self.cmax > 1 else 1), finished
        cdef int i, j, v = -1, u, ng, ties = 0, length = 0
        for i in range(self.n):
            if self.r[i] <= tolerance and self.r[i] + self.d[i] + self.q[i] >= self.cmax - tolerance:
                ties += 1
                if random_below(self.bitgen, ties) == 0:
                    v = i
        while v >= 0:
            self.path[length] = v
            length += 1
            # a critical successor that starts when v ends: the next op of the machine or one of the next group
            u = -1
            ties = 0
            finished = self.r[v] + self.d[v]
            i = self.ms[v]
            if i >= 0 and self.r[i] + self.d[i] + self.q[i] >= self.cmax - tolerance \
                    and finished - tolerance <= self.r[i] <= finished + tolerance:
                ties = 1
                u = i
            ng = self.gnext[self.grp[v]]
            if ng >= 0:
                for j in range(self.gstart[ng], self.gstart[ng + 1]):
                    i = self.gmem[j]
                    if self.r[i] + self.d[i] + self.q[i] >= self.cmax - tolerance \
                            and finished - tolerance <= self.r[i] <= finished + tolerance:
                        ties += 1
                        if random_below(self.bitgen, ties) == 0:
                            u = i
            v = u
        return length

    cdef void iterate(self) noexcept nogil:
        """
        One iteration: makes the best move of a critical path that is not tabu.

        - The ops of one random critical path are taken out one after the other, in random order, and their
          insertions are valued, until neighborhood_size evaluations are used up. Taking an op out costs one
          evaluation, since it takes as long as building the schedule, and every position that is valued costs one.
        - The insertion with the shortest path through the moved op is made, also if the makespan gets longer. Ties
          are broken at random. The path through the op, not the estimated makespan, because with several critical
          paths most moves leave the makespan where it is, and the path still tells which of them gets the op out of
          the way.
        - An op that leaves a machine may not be put on that machine again for the tabu tenure, neither where it was
          nor elsewhere, unless the move is expected to beat the best solution of the search (aspiration).
        - The tenure is tabu_list_size, and one tabu_list_size more for every reset_threshold iterations without a
          new best solution. After three stages it starts again with tabu_list_size. (The tenure that later works
          give for Mastrolilli and Gambardella, length of the critical path plus number of machines of the op, was
          tried: no better, no worse, and it has no parameter.)
        - If all insertions are tabu one of them is made at random. If no op of the path can move, which needs
          forbidden pairs or ops without another place, a random op is put on a random feasible position.
        """
        cdef double tolerance = EPS * (self.cmax if self.cmax > 1 else 1)
        cdef int length, i, j, c, v, k, t, evaluations = 0
        cdef int chosen_v = -1, chosen_k = 0, chosen_x = 0, ties = 0, tabu_v = -1, tabu_k = 0, tabu_x = 0, n_tabu = 0
        cdef double est, chosen_est = 0
        cdef long long stage = 0

        length = self.critical_path()
        # random order, so that the limit cuts off a random part of the path
        for i in range(length - 1, 0, -1):
            j = <int> random_below(self.bitgen, i + 1)
            t = self.path[i]
            self.path[i] = self.path[j]
            self.path[j] = t

        for i in range(length):
            if evaluations + 2 > self.budget:
                break
            v = self.path[i]
            evaluations += 1
            if not self.without(v):
                continue
            c = self.insertions(v, 0, self.budget - evaluations)
            evaluations += c
            for j in range(c):
                k = self.c_k[j]
                est = self.c_est[j]
                if self.tabu_until[<Py_ssize_t> v * self.n_machines + k] > self.it \
                        and not self.c_bound[j] < self.best - tolerance:
                    # one of the tabu insertions with equal probability, needed only if there is no other one
                    if chosen_v < 0:
                        n_tabu += 1
                        if random_below(self.bitgen, n_tabu) == 0:
                            tabu_v = v
                            tabu_k = k
                            tabu_x = self.c_x[j]
                    continue
                if chosen_v < 0 or est < chosen_est - tolerance:
                    ties = 1
                elif est <= chosen_est + tolerance:
                    ties += 1
                    if random_below(self.bitgen, ties) != 0:
                        continue
                else:
                    continue
                chosen_v = v
                chosen_k = k
                chosen_x = self.c_x[j]
                chosen_est = est

        if chosen_v < 0 and tabu_v >= 0:
            chosen_v = tabu_v
            chosen_k = tabu_k
            chosen_x = tabu_x
        if chosen_v < 0:
            # Nothing on the path can move. The ops are tried in a row from a random one, as many as there are
            # evaluations left: on a large instance where no op can move this would take too long otherwise. There is
            # at least one left, because the loop above leaves one for a position. The positions do not count here,
            # one of them is drawn without a look at its value.
            v = <int> random_below(self.bitgen, self.n)
            t = self.budget - evaluations
            for i in range(self.n if self.n < t else t):
                evaluations += 1
                if self.without(v):
                    c = self.insertions(v, 1, self.n + self.n_machines)
                    if c > 0:
                        j = <int> random_below(self.bitgen, c)
                        chosen_v = v
                        chosen_k = self.c_k[j]
                        chosen_x = self.c_x[j]
                        break
                v = v + 1 if v + 1 < self.n else 0

        self.evaluations = evaluations
        if chosen_v >= 0:
            if self.reset_threshold > 0:
                stage = (self.stagnation // self.reset_threshold) % TENURE_STAGES
            k = <int> (<Py_ssize_t> chosen_v * self.n_machines + self.mach[chosen_v])
            if self.count_tabu_moves and self.tabu_until[k] <= self.it:
                self.tabu_moves[self.n_tabu_moves] = k
                self.n_tabu_moves += 1
            self.tabu_until[k] = self.it + 1 + self.tenure * (1 + stage)
            self.move(chosen_v, chosen_k, chosen_x)
            if not self.forward():
                self.failed = 1
                return
            self.backward()
            if self.cmax < self.best - tolerance:
                self.stagnation = 0
            else:
                self.stagnation += 1
            if self.cmax < self.best:
                self.best = self.cmax
                self.best_it = self.it
            self.remember()
        else:
            self.stagnation += 1
        self.it += 1

        # tabu_moves keeps the (op, machine) pairs that are tabu in the next iteration
        j = 0
        while j < self.n_tabu_moves:
            if self.tabu_until[self.tabu_moves[j]] > self.it:
                j += 1
            else:
                self.n_tabu_moves -= 1
                self.tabu_moves[j] = self.tabu_moves[self.n_tabu_moves]

    # ------------------------------------------------------------------ interface

    def run(self, long long iterations, double[::1] makespans=None, int[::1] evaluations=None,
            int[::1] tabu_moves=None):
        """
        Makes a number of iterations without holding the interpreter lock.

        :type iterations: int
        :param iterations: number of iterations to make

        :type makespans: nparray
        :param makespans: if not None, array of doubles of at least that length which gets the makespan of the
            current solution after every iteration. Then the two other arrays are needed as well.

        :type evaluations: nparray
        :param evaluations: array of ints which gets the number of evaluations of every iteration

        :type tabu_moves: nparray
        :param tabu_moves: array of ints which gets the number of tabu moves after every iteration. The search has to
            be made with count_tabu_moves.

        :returns: None
        """
        cdef long long i
        cdef bint record = makespans is not None
        if record:
            if evaluations is None or tabu_moves is None or not self.count_tabu_moves:
                raise ValueError('recording needs all three arrays and a search that counts the tabu moves')
            if min(makespans.shape[0], evaluations.shape[0], tabu_moves.shape[0]) < iterations:
                raise ValueError('an array is shorter than the number of iterations')
        if self.failed:
            raise RuntimeError('the search has failed')
        with nogil:
            for i in range(iterations):
                self.iterate()
                if self.failed:
                    break
                if record:
                    makespans[i] = self.cmax
                    evaluations[i] = self.evaluations
                    tabu_moves[i] = self.n_tabu_moves
        if self.failed:
            raise RuntimeError('a move made the solution infeasible, this is a bug in JSSP')

    @property
    def iterations(self):
        """number of iterations made so far"""
        return self.it

    @property
    def makespan(self):
        """makespan of the current solution"""
        return self.cmax

    @property
    def best_makespan(self):
        """makespan of the best solution so far"""
        return self.best

    @property
    def best_iteration(self):
        """iteration (counted from 0) that found the best solution, -1 if that is the initial solution"""
        return self.best_it

    cdef operation_list(self):
        """:returns: the current solution as an operation list. forward() has to be called before."""
        order = np.asarray(self.topo)
        result = np.empty((self.n, 4), dtype=np.intc)
        result[:, :3] = np.asarray(self.rows)[order]
        result[:, 3] = np.asarray(self.mach)[order]
        return result

    def operations(self):
        """
        :rtype: nparray
        :returns: operation list of the current solution. It is a topological order of the schedule, so it keeps the
            order on every machine and has every op after all ops that it waits for.
        """
        return self.operation_list()

    def solutions(self):
        """
        Gets the best solutions that the search has seen, the best first and of equally good ones the first found.

        :rtype: [(float, nparray, bool)]
        :returns: makespan, operation list, and whether it is the initial solution. There are fewer than
            num_solutions if the search has not seen as many different ones.
        """
        cdef int spare = self.capacity, slot
        cdef double cmax = self.cmax
        self.store(spare)
        result = []
        for slot in sorted(range(self.n_pool), key=lambda j: (self.pool_value[j], self.pool_found[j])):
            self.load(slot)
            if not self.forward() or self.cmax != self.pool_value[slot]:
                raise RuntimeError('a solution of the search cannot be rebuilt, this is a bug in JSSP')
            result.append((self.cmax, self.operation_list(), self.pool_found[slot] < 0))
        self.load(spare)
        self.forward()
        self.backward()
        if self.cmax != cmax:
            raise RuntimeError('the current solution cannot be rebuilt, this is a bug in JSSP')
        return result

    # ------------------------------------------------------------------ for the tests

    def machine_sequences(self):
        """:returns: the ops of every machine in their order"""
        cdef int k, i
        result = []
        for k in range(self.n_machines):
            sequence = []
            i = self.mfirst[k]
            while i >= 0:
                sequence.append(i)
                i = self.ms[i]
            result.append(sequence)
        return result

    def insertions_of(self, int op):
        """
        :returns: every feasible position of an op but the one it has, as a dict {(machine, op after which it goes or
            -1): (longest path through the op, estimated makespan)}, or None if the op cannot be taken out. Only
            those on its own machine if probability_change_machine is 0.
        """
        if not 0 <= op < self.n:
            raise ValueError(f'there is no operation {op}')
        if not self.without(op):
            return None
        return {
            (self.c_k[j], self.c_x[j]): (self.c_est[j], self.c_bound[j])
            for j in range(self.insertions(op, 1, self.n + self.n_machines))
        }
