# Security

## What a run can do

One run of `audit.py` reads at most 65537 bytes from standard input and writes one line to standard output. It opens no other file for data, starts no process and uses no network. The policy ignores the clock and the environment. Tests check this with a Python audit hook and a review of the source.

`demo/run_demo.py` starts `audit.py` as a child process. With `--output` it also creates one new directory with two files.

## Untrusted input

- Input is treated as hostile text. Size and nesting are bounded before the JSON decoder runs.
- Any malformed byte, duplicate key, wrong type or value out of range rejects the whole batch.
- Error messages are fixed strings. Input never reaches an error message.
- A valid report repeats only array and drive ids, which must match `A01` to `A99` and `D001` to `D999`.

The Python interpreter and the checkout are trusted. A changed `audit.py` or a hostile interpreter is out of scope.

## What a report must not be used for

Do not connect the output to an automatic action. A decision starts a review by a person. The reserve is a budget line and gives no permission to remove a drive.

## Reporting a problem

Open an issue in this repository. Use invented readings like those in `examples/`. Please leave out real serial numbers, host names, exports and logs.
