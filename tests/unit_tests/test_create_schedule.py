import datetime
import unittest

from JSSP.solution._schedule_creator import _get_n_colors, make_gantt_chart_figure
from tests.util import csv_data_solution_factory, rm_tree, tmp_dir


class TestSchedule(unittest.TestCase):

    def setUp(self) -> None:
        self.output_file = tmp_dir / 'test_output'

    def tearDown(self) -> None:
        rm_tree(tmp_dir)

    def test_create_continuous_xlsx_schedule(self):
        solution_obj = csv_data_solution_factory.get_solution()

        # test without suffix
        solution_obj.create_schedule_xlsx_file(self.output_file, continuous=True)
        self.assertTrue(self.output_file.with_suffix('.xlsx').exists())

        output_file = self.output_file.with_suffix('.xlsx')

        # test with suffix
        output_file.unlink()
        solution_obj.create_schedule_xlsx_file(output_file, continuous=True)
        self.assertTrue(output_file.exists())

        # test as string
        output_file.unlink()
        solution_obj.create_schedule_xlsx_file(str(output_file), continuous=True)
        self.assertTrue(output_file.exists())

    def test_create_schedule_w_start_and_end_times(self):
        solution_obj = csv_data_solution_factory.get_solution()
        solution_obj.create_schedule_xlsx_file(self.output_file,
                                               start_date=datetime.date.today(),
                                               start_time=datetime.time(10, 0),
                                               end_time=datetime.time(21, 0))
        self.assertTrue(self.output_file.with_suffix('.xlsx').exists())

    def test_create_continuous_gantt_chart(self):
        solution_obj = csv_data_solution_factory.get_solution()

        # test without suffix
        solution_obj.create_gantt_chart_html_file(self.output_file, continuous=True)
        self.assertTrue(self.output_file.with_suffix('.html').exists())

        output_file = self.output_file.with_suffix('.html')

        # test with suffix
        output_file.unlink()
        solution_obj.create_gantt_chart_html_file(output_file, continuous=True)
        self.assertTrue(output_file.exists())

        # test as string
        output_file.unlink()
        solution_obj.create_gantt_chart_html_file(str(output_file), continuous=True)
        self.assertTrue(output_file.exists())

    def test_create_gantt_chart_w_start_and_end_times(self):
        solution_obj = csv_data_solution_factory.get_solution()
        solution_obj.create_gantt_chart_html_file(self.output_file,
                                                  start_date=datetime.date.today(),
                                                  start_time=datetime.time(10, 0),
                                                  end_time=datetime.time(21, 0))
        self.assertTrue(self.output_file.with_suffix('.html').exists())


class TestGanttChartFigure(unittest.TestCase):

    def test_figure_contents(self):
        solution_obj = csv_data_solution_factory.get_solution()
        data = solution_obj.data
        fig = make_gantt_chart_figure(solution_obj, title='test title', continuous=True)

        self.assertEqual('test title', fig.layout.title.text)

        # one row per machine, machine 0 at the top (plotly lists the y categories bottom to top)
        self.assertEqual([f'Machine-{machine}' for machine in reversed(range(data.total_number_of_machines))],
                         list(fig.layout.yaxis.categoryarray))

        # one series for the setup times and one per job
        self.assertEqual({'setup'} | {f'Job {job}' for job in range(data.total_number_of_jobs)},
                         {trace.name for trace in fig.data})

        # every operation is drawn as two bars: its setup and its run
        self.assertEqual(2 * data.total_number_of_tasks, sum(len(trace.y) for trace in fig.data))

    def test_job_colors(self):
        for n in (1, 2, 10, 50):
            colors = _get_n_colors(n)
            self.assertEqual(n, len(set(colors)), f"{n} colors should be distinct")
            self.assertEqual(colors, _get_n_colors(n), "colors should not change between calls")
            for rgb in colors:
                self.assertEqual(3, len(rgb))
                self.assertTrue(all(0 <= channel <= 255 for channel in rgb))


if __name__ == '__main__':
    unittest.main()
