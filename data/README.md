# Problem instances

| Folder | Format | What it is |
|---|---|---|
| [setup_times_example](setup_times_example) | csv | A sample instance with sequence dependent setup times: 50 jobs, 222 tasks, 8 machines. The README example, most notebooks and most tests use it. It is not a published benchmark and has no known optimum. |
| [fjs_data](fjs_data) | `.fjs` | 313 public flexible job shop instances (Barnes, Brandimarte, Dauzere, Hurink), without setup times. [fjs_data/README.md](fjs_data/README.md) explains the format. |

`SpreadsheetData` reads the csv format, which is described in the
[documentation](https://job-shop-schedule-problem.readthedocs.io/en/latest/input_data.html), and `FJSData` reads `.fjs` files.
[benchmarks](../benchmarks) compares JSSP's results on the Brandimarte instances with the best known makespans.
