How It Works
============

This page explains how JSSP describes a schedule and what its two algorithms do with it. It assumes that you know the
problem (:doc:`problem_description`). To run a search, :doc:`getting_started` is enough.

The Schedule
------------

A solution is a list of operations, one row ``[job, task, sequence, machine]`` per task. JSSP goes through it from top
to bottom and adds every operation to the end of its machine:

1. The operation waits until the one before it on the machine has ended, and all tasks of its job with a lower sequence
   number. Tasks with the same sequence number do not wait for each other. Earlier gaps are not filled.
2. The machine is set up. The setup time depends on the task and on the one before it on the machine. The first
   operation of a machine has no setup.
3. The operation runs for the processing time of the task on that machine.

The *makespan* is the time at which the last operation ends. A list is infeasible if a task is above one of its job with
a lower sequence number, if a machine cannot run its task, or if the setup time between two tasks that follow each other
on a machine is -1, called a *forbidden pair* here. Different lists can describe the same schedule, because only the
machine of every task and the order on every machine matter.

A Small Example
~~~~~~~~~~~~~~~

There are two machines and two jobs with two tasks each. ``0_1`` is task 1 of job 0, with the sequence number 1.

====  ========  =======
Task  Machines  Minutes
====  ========  =======
0_0   0         3
0_1   1         2
1_0   0 or 1    4
1_1   1         3
====  ========  =======

A setup takes 1 minute after a task of the other job, and no time after one of the same job. ``0_0`` must not directly
follow ``1_0`` on a machine. This script computes the schedule of a list and lets tabu search improve it:

.. code-block:: python

    import numpy as np
    import pandas as pd

    from JSSP import Solver, SpreadsheetData
    from JSSP.solution import Solution


    def make_data():
        job_tasks = pd.DataFrame({
            'Job': [0, 0, 1, 1],
            'Task': [0, 1, 0, 1],
            'Sequence': [0, 1, 0, 1],
            'Usable_Machines': [[0], [1], [0, 1], [1]],
            'Processing_Times': [[3], [2], [4, 4], [3]],
        })
        machines = pd.DataFrame({'Machine': [0, 1], 'RunSpeed': [1, 1]})
        # row = the task that is set up, column = the task before it on the machine
        setup_times = pd.DataFrame(
            [['0_0', -1, -1, -1, 1],
             ['0_1', 0, -1, 1, 1],
             ['1_0', 1, 1, -1, -1],
             ['1_1', 1, 1, 0, -1]],
            columns=['', '0_0', '0_1', '1_0', '1_1'],
        )
        return SpreadsheetData(setup_times, machines, job_tasks)


    def print_schedule(solution):
        """One column per minute: the number of the job, s for a setup, a dot where the machine waits."""
        machines = ['', '']
        for operation in solution.get_operation_list_for_machine(continuous=True):
            machines[operation.machine] += '.' * int(operation.wait) + 's' * int(operation.setup)
            machines[operation.machine] += str(operation.job_id) * int(operation.runtime)
        print(f'makespan {solution.makespan:.0f}')
        print(f'  machine 0: {machines[0]}')
        print(f'  machine 1: {machines[1]}')


    def main():
        data = make_data()
        first = Solution(data, np.array([[0, 0, 0, 0],
                                         [1, 0, 0, 0],
                                         [0, 1, 1, 1],
                                         [1, 1, 1, 1]], dtype=np.intc))
        print_schedule(first)

        for iterations in 1, 2:
            solution = Solver(data).tabu_search_iter(
                iterations, num_processes=1, probability_change_machine=1, initial_solutions=[first]
            )
            print_schedule(solution)


    if __name__ == '__main__':
        main()

It prints the schedule of the list, then the best one after one iteration and after two. No choice is left to chance,
because the search looks at every machine:

.. code-block:: text

    makespan 12
      machine 0: 000s1111
      machine 1: ...00...s111
    makespan 11
      machine 0: 000
      machine 1: 1111s00s111
    makespan 10
      machine 0: 000
      machine 1: 1111111s00

No schedule of this instance is shorter than 10 minutes.

Initial Solutions
-----------------

``Solver`` starts from random schedules. Again and again it draws an unfinished job, one of its next tasks, and one of
the machines that can run the task, and draws anew if that makes a forbidden pair. If it gets stuck it starts over, and
after 100 attempts it raises an ``InfeasibleSolutionException``.

You can pass your own solutions as ``initial_solutions`` or ``population``. Random ones fill up what is missing.
``SolutionFactory`` also makes solutions that always go on with the task that has the shortest, or the longest, average
processing time.

Tabu Search
-----------

Tabu search [Glover1989]_ changes one schedule step by step. Every iteration makes the best allowed move that it
finds, even if the schedule gets longer. The last moves may not be undone for a while, they are *tabu*.

Which Moves Are Tried
~~~~~~~~~~~~~~~~~~~~~

Every schedule has a *critical path*: a chain of operations from its start to its end, in which each one, with its
setup, starts when the one before it ends, because it needs the same machine or has to wait for its job. In the first
schedule of the example it is ``0_0``, ``1_0``, ``1_1``. Without setup times, only moving an operation on this path can
make the schedule shorter.

So an iteration works on one critical path [NowickiSmutnicki1996]_, a random one if there are several. It takes the
operations of the path out of the schedule, one at a time in random order, and looks for another place on the same
machine, and with the probability ``probability_change_machine`` on each other machine that can run the operation.

Moves that make a forbidden pair, or operations that wait for each other in a circle, are left out. On every machine
only an interval is tried: the places before and after it are not better than the ones inside. With setup times that is
a rule of thumb.

``neighborhood_size`` limits the work of an iteration. Taking an operation out counts as one evaluation, and so does
every place that is tried. When the limit is reached, the rest of the path is not looked at.

How a Move Is Valued
~~~~~~~~~~~~~~~~~~~~

Once an operation is out, the search computes for all others when they can start and how long the way from their end
to the end of the schedule is. The longest path through the operation at a new place is then a short sum: its earliest
start, its setup, its run, and the longest way that follows. This is the value of the move, or the longest path through
the operation after it if that is longer, since the setup of that one changes too. No schedule is built.

For ``1_0`` in the first schedule of the example:

==========================  =====  ==============  ==================================
Place                       Value  Makespan after
==========================  =====  ==============  ==================================
machine 0, before ``0_0``                          forbidden pair
machine 1, before ``0_1``   11     11
machine 1, before ``1_1``   14     13
machine 1, after ``1_1``                           circle, ``1_1`` waits for ``1_0``
==========================  =====  ==============  ==================================

The search makes the move with the smallest value, or a random one of several. Here that is 11: 4 minutes for ``1_0``,
1 + 2 for ``0_1`` and 1 + 3 for ``1_1``. The other two operations of the path have no better place.

Without setup times the value is exact: the makespan after the move is the value, or the makespan without the
operation if that is longer. With setup times this is an estimate that can be too high or too low, because some paths
are still counted with the old setup time of the operation after the new place. Hence the 14 in the table: ``1_1``
needs no setup after ``1_0``, but on the path through its job it is counted with the minute that it needs after
``0_1``. After every move the schedule is computed in full, so the makespan of a solution is always exact.

What Is Tabu
~~~~~~~~~~~~

For ``tabu_list_size`` iterations, an operation that was moved may not be put anywhere on the machine that it left. If
it moved within a machine, it can only go to others. The exception (*aspiration*): a tabu move is allowed if the
makespan expected after it is shorter than the best one that the search has found.

If all places found are tabu, the search takes a random one of them. If it found none, it puts a random operation
at a random feasible place, tabu or not.

After ``reset_threshold`` iterations without a new best solution, new moves become tabu for twice as long, and after
as many again for three times as long. Then it starts over with ``tabu_list_size``, as it does when a new best solution
is found. Nothing else is reset: the search does not return to its best solution or start from a new one.

Parallel Searches
~~~~~~~~~~~~~~~~~

``num_processes`` searches run at the same time (more if you pass more initial solutions), each with a process, an
initial solution and random numbers of its own. They do not exchange solutions, and ``Solver`` returns the best one of
all. So more processes are more attempts, not a faster search. In a simulation, sharing solutions made the schedules
only slightly shorter on average, too little to justify the extra complexity.

Genetic Algorithm
-----------------

The genetic algorithm works on ``population_size`` schedules, in a single process. In every generation they are
paired, and every pair has two children that compete with their parents.

**Selection.** Every solution is a parent once per generation (one is left over if their number is odd). So the
selection method decides who is paired with whom, not who survives. ``RANDOM``, the default, pairs them at random.
``TOURNAMENT`` takes the best of ``selection_size`` random solutions as the next parent, so good solutions are mostly
paired with each other. ``FITNESS_PROPORTIONATE`` prefers solutions with a shorter makespan.

**Crossover.** A child gets a random block of consecutive rows from one parent, and the other rows from the other
parent, in their order there. These go above the block, or below it if the first row of their job in the block has a
lower sequence number. Every row keeps its machine. For the second child the parents are swapped.

This keeps the tasks of a job in order: what has to run between two tasks of the block is in the block too, because
the parent is feasible, and the rule puts the others on the right side. So only a forbidden pair can make a child
infeasible. Then, or if the child is a copy of a parent, the crossover is tried again. If 100 attempts fail, the parent
takes the place of the child.

**Mutation.** There are two, and a child gets each of them with ``mutation_probability``. One puts a random operation
on a random one of its machines, possibly the same. The other moves a random operation to another place in the list,
between the tasks of its job that have to come before and after it.

**Competition.** Each child competes with one parent, matched so that children and parents are as similar as possible
in the machines of the tasks and the order of the list. The child takes the parent's place unless the parent is
better: a shorter makespan, or with equal makespans machines that end earlier. If the winner is in the next generation
already, the loser goes on instead, or a new random solution if that is there too.

This is called deterministic crowding. If the best two of parents and children went on instead, the solutions would
become alike much sooner, and the crossover would find little new. The price is a slow start: give the algorithm about
1000 generations or more, and several thousand if there are setup times.

Seeds
-----

All random choices of a search follow from its ``seed``. In tabu search every process gets seeds of its own from it,
however many processes there are: with the same seed, a run with four contains the two searches of a run with two.

The same seed and parameters repeat a search that is bounded by iterations, but not one that is bounded by time.
:ref:`getting_started:Reproducible Runs` has the details.

Which Algorithm to Use
----------------------

Start with tabu search. In the `published results`_ it comes closer to the best known makespans on average, though the
genetic algorithm is better on some instances. If the schedule matters, try both. The first script in :doc:`examples`
starts the genetic algorithm from the solutions of tabu search. The published results do not show whether that is
better.

They are for ten instances without setup times [Brandimarte1993]_, and for a fixed number of iterations, not for equal
run times. If they name JSSP 2.1.0, they are from the two algorithms that the ones on this page have replaced.

What Comes from the Literature
------------------------------

The moves of the tabu search, the interval, and that the pair of operation and machine becomes tabu follow
[MastrolilliGambardella2000]_, as later works describe them. Changing machine and place in one move is older
[DauzerePaulli1997]_, and so is valuing a move by a longest path [Taillard1994]_. JSSP's own are the value as it is
computed here, the test for circles, how long a move is tabu, the exceptions from that, and the handling of setup
times, forbidden pairs and shared sequence numbers. For other ways to handle setup times see
[GonzalezVelaVarela2013]_ and [ShenDauzereNeufeld2018]_.

The crossover is a variant of the order crossover [Davis1985]_. That the block does not keep its position in the list,
and the rule for what goes above and below it, are JSSP's own.
:class:`~JSSP.genetic_algorithm.ga.GeneticAlgorithmAgent` names the source of the crowding rule.

.. [Brandimarte1993] P. Brandimarte, "Routing and scheduling in a flexible job shop by tabu search",
   Annals of Operations Research 41(3):157-183, 1993.
.. [DauzerePaulli1997] S. Dauzère-Pérès, J. Paulli, "An integrated approach for modeling and solving the general
   multiprocessor job-shop scheduling problem using tabu search", Annals of Operations Research 70:281-306, 1997.
.. [Davis1985] L. Davis, "Applying adaptive algorithms to epistatic domains", IJCAI 1985, pp. 162-164.
.. [Glover1989] F. Glover, "Tabu search, part I", ORSA Journal on Computing 1(3):190-206, 1989.
.. [GonzalezVelaVarela2013] M. A. González, C. R. Vela, R. Varela, "An efficient memetic algorithm for the flexible job
   shop with setup times", ICAPS 2013, pp. 91-99.
.. [MastrolilliGambardella2000] M. Mastrolilli, L. M. Gambardella, "Effective neighbourhood functions for the flexible
   job shop problem", Journal of Scheduling 3(1):3-20, 2000.
.. [NowickiSmutnicki1996] E. Nowicki, C. Smutnicki, "A fast taboo search algorithm for the job shop problem",
   Management Science 42(6):797-813, 1996.
.. [ShenDauzereNeufeld2018] L. Shen, S. Dauzère-Pérès, J. S. Neufeld, "Solving the flexible job shop scheduling problem
   with sequence-dependent setup times", European Journal of Operational Research 265(2):503-516, 2018.
.. [Taillard1994] E. Taillard, "Parallel taboo search techniques for the job shop scheduling problem",
   ORSA Journal on Computing 6(2):108-117, 1994.

.. _published results: https://github.com/mcfadd/Job_Shop_Schedule_Problem/blob/master/benchmarks/results/brandimarte.md
