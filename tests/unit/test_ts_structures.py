from JSSP.tabu_search.ts import _SolutionSet, _TabuList
from JSSP.util import Heap


def test_solution_set_add(csv_data_solution_factory):
    solution_set = _SolutionSet()

    # add a Solution
    solution_obj1 = csv_data_solution_factory.get_solution()
    solution_set.add(solution_obj1)

    # make sure Solution was added
    assert solution_obj1 in solution_set
    assert solution_set.size == 1

    # add another Solution
    solution_obj2 = csv_data_solution_factory.get_solution()
    solution_set.add(solution_obj2)

    # make sure last Solution was added
    assert solution_obj2 in solution_set
    assert solution_set.size == 2


def test_solution_set_remove(csv_data_solution_factory):
    solution_set = _SolutionSet()

    # add a Solution
    solution_obj1 = csv_data_solution_factory.get_solution()
    solution_set.add(solution_obj1)

    # make sure Solution was added
    assert solution_obj1 in solution_set

    # remove the Solution
    solution_set.remove(solution_obj1)

    # make sure solution was removed
    assert solution_obj1 not in solution_set
    assert solution_set.size == 0


def test_tabu_list_enqueue(csv_data_solution_factory):
    # add solutions to tabu list
    tabu_list = _TabuList()
    size = 100
    while tabu_list.solutions.size < size:
        sol = csv_data_solution_factory.get_solution()
        tabu_list.put(sol)
        assert sol in tabu_list

    assert len(tabu_list) == size


def test_tabu_list_dequeue(csv_data_solution_factory):
    initial_solution = csv_data_solution_factory.get_solution()

    # build tabu_list and solutions list
    tabu_list = _TabuList()
    tabu_list.put(initial_solution)
    lst = [initial_solution]
    size = 100
    while tabu_list.solutions.size < size:
        solution_obj = csv_data_solution_factory.get_solution()
        tabu_list.put(solution_obj)
        lst.append(solution_obj)

    # check that solutions are dequeued in correct order
    i = 0
    while 0 < tabu_list.solutions.size:
        assert lst[i] in tabu_list
        assert lst[i] == tabu_list.get()
        assert lst[i] not in tabu_list
        i += 1


def test_max_heap(csv_data_solution_factory):
    heap_size = 50
    heap = Heap(max_heap=True)
    for _ in range(heap_size):
        heap.push(csv_data_solution_factory.get_solution())

    assert len(heap) == heap_size

    while len(heap) > 1:
        sol = heap.pop()
        assert sol >= heap[0], 'the worst solution (greatest makespan) should be at the top'
