import copy
import importlib.util
import unittest

from JSSP import FJSData
from JSSP.solution import SolutionFactory
from tests.util import project_root

# benchmarks/ is a folder of scripts, not a package, so the module is loaded from its path
_spec = importlib.util.spec_from_file_location('run_benchmark', project_root / 'benchmarks' / 'run_benchmark.py')
run_benchmark = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_benchmark)


class TestBenchmarkChecker(unittest.TestCase):
    """
    The published benchmark numbers rest on run_benchmark.verify_schedule, which re-derives a makespan
    without using JSSP. These tests check that it agrees with JSSP on valid schedules and refuses broken ones.
    """

    instances = [project_root / 'data/fjs_data/Brandimarte' / f'Brandimarte_Mk{i:02d}.fjs' for i in (1, 4, 8)]

    def setUp(self) -> None:
        self.instance = self.instances[0]
        self.jobs = run_benchmark.parse_fjs(self.instance)
        solution = SolutionFactory(FJSData(self.instance)).get_solution()
        self.operations = [[int(value) for value in row] for row in solution.operation_2d_array]

    def test_parser_agrees_with_fjs_data(self):
        for instance in self.instances:
            data = FJSData(instance)
            jobs = run_benchmark.parse_fjs(instance)

            self.assertEqual(data.total_number_of_jobs, len(jobs))
            self.assertEqual(data.total_number_of_tasks, sum(len(job) for job in jobs))
            for job_id, job in enumerate(jobs):
                for task_id, durations in enumerate(job):
                    for machine in range(data.total_number_of_machines):
                        # FJSData marks a machine that cannot run a task with -1
                        self.assertEqual(
                            durations.get(machine, -1),
                            data.get_runtime(job_id, task_id, machine),
                            f'{instance.name}: job {job_id} task {task_id} machine {machine}',
                        )

    def test_makespan_agrees_with_jssp(self):
        for instance in self.instances:
            jobs = run_benchmark.parse_fjs(instance)
            for solution in SolutionFactory(FJSData(instance)).get_n_solutions(20):
                operations = [[int(value) for value in row] for row in solution.operation_2d_array]
                self.assertEqual(solution.makespan, run_benchmark.verify_schedule(jobs, operations), instance.name)

    def test_missing_task_is_rejected(self):
        self.operations.pop()
        with self.assertRaisesRegex(ValueError, 'tasks are scheduled'):
            run_benchmark.verify_schedule(self.jobs, self.operations)

    def test_task_out_of_order_is_rejected(self):
        operations = copy.deepcopy(self.operations)
        second = next(i for i, operation in enumerate(operations) if operation[1] == 1)
        first = next(
            i for i, operation in enumerate(operations) if operation[0] == operations[second][0] and operation[1] == 0
        )
        operations[first], operations[second] = operations[second], operations[first]
        with self.assertRaisesRegex(ValueError, 'out of order'):
            run_benchmark.verify_schedule(self.jobs, operations)

    def test_task_on_wrong_machine_is_rejected(self):
        operations = copy.deepcopy(self.operations)
        all_machines = {machine for job in self.jobs for task in job for machine in task}
        index, wrong_machine = next(
            (i, min(all_machines - set(self.jobs[job][task])))
            for i, (job, task, _, _) in enumerate(operations)
            if all_machines - set(self.jobs[job][task])
        )
        operations[index][3] = wrong_machine
        with self.assertRaisesRegex(ValueError, 'cannot run on machine'):
            run_benchmark.verify_schedule(self.jobs, operations)

    def test_published_results_verify(self):
        # raises SystemExit if a stored schedule does not reproduce its reported makespan
        run_benchmark.verify_results(run_benchmark.DEFAULT_OUTPUT)


if __name__ == '__main__':
    unittest.main()
