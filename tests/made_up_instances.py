"""
Small instances that are written as csv files, so that SpreadsheetData and the independent checker both read them.
"""

import csv
import random


def write_instance(directory, job_tasks, speeds, setup_time=None):
    """
    Writes the three csv files of an instance.

    :param directory: folder to write to
    :param job_tasks: rows of (job, task, sequence, usable machines, pieces) or of (job, task, sequence, usable
        machines, None, processing times), sorted by job and task
    :param speeds: run speed of every machine
    :param setup_time: function (row, column) -> minutes that the task of row job_tasks[row] needs after the task of
        job_tasks[column] on the same machine, -1 if that is not allowed; None for no setup times

    :returns: paths of the setup times, the machine speeds and the job-tasks, as SpreadsheetData takes them
    """
    paths = directory / 'sequenceDependencyMatrix.csv', directory / 'machineRunSpeed.csv', directory / 'jobTasks.csv'
    labels = [f'{job}_{task}' for job, task, *_ in job_tasks]
    with open(paths[0], 'w', newline='') as file:
        writer = csv.writer(file)
        writer.writerow(['', *labels])
        for row, label in enumerate(labels):
            writer.writerow([label, *(setup_time(row, column) if setup_time else 0 for column in range(len(labels)))])
    with open(paths[1], 'w', newline='') as file:
        writer = csv.writer(file)
        writer.writerow(['Machine', 'RunSpeed'])
        writer.writerows(enumerate(speeds))
    with open(paths[2], 'w', newline='') as file:
        writer = csv.writer(file)
        writer.writerow(['Job', 'Task', 'Sequence', 'Usable_Machines', 'Pieces', 'Processing_Times'])
        for job, task, sequence, machines, pieces, *processing_times in job_tasks:
            writer.writerow(
                [
                    job,
                    task,
                    sequence,
                    f'[{" ".join(map(str, machines))}]',
                    '' if pieces is None else pieces,
                    f'[{" ".join(map(str, processing_times[0]))}]' if processing_times else '',
                ]
            )
    return paths


def write_random_instance(
    directory, seed, jobs=14, machines=6, max_setup_time=25, forbidden_between_jobs=0.04, forbidden_in_a_job=0.3
):
    """
    Writes an instance with tasks that share a sequence number, machines of different speeds, setup times and
    forbidden pairs. The same seed gives the same instance.

    :param forbidden_between_jobs: share of the pairs of tasks of different jobs that must not follow each other
    :param forbidden_in_a_job: the same for two tasks of one job

    :returns: paths of the setup times, the machine speeds and the job-tasks
    """
    generator = random.Random(seed)
    speeds = [generator.randint(40, 120) for _ in range(machines)]
    job_tasks = []
    for job in range(jobs):
        task = 0
        for sequence in range(generator.randint(3, 5)):
            # one to three tasks share every sequence number
            for _ in range(generator.choice([1, 1, 2, 2, 3])):
                usable_machines = sorted(generator.sample(range(machines), generator.randint(1, min(4, machines))))
                job_tasks.append((job, task, sequence, usable_machines, generator.randint(500, 9000)))
                task += 1

    def setup_time(row, column):
        share = forbidden_in_a_job if job_tasks[row][0] == job_tasks[column][0] else forbidden_between_jobs
        return -1 if row == column or generator.random() < share else generator.randint(0, max_setup_time)

    return write_instance(directory, job_tasks, speeds, setup_time)
