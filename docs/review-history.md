# Review history

## v0.1.0 author checks

The author's AI tooling built this version and ran the checks below. They are author checks. No review by a second AI provider had happened when version 0.1.0 was built, and no Windows run or hosted CI run had taken place.

A mutation spot-check changed `audit.py` in 38 places, one at a time. The suite caught 36. One survivor showed that a length guard for long numbers had no effect, so the guard was removed. The other had no direct test, and now has one: `test_non_ascii_text_is_refused_outside_strings_before_decoding`.

A separate read-only audit pass by the same tooling then tried to break the candidate against its specification. It found no fault in `audit.py`. Its findings are listed here with the fixes.

| Finding | Change |
|---|---|
| Ctrl-C between creating a file or directory and recording it left output behind in 2 of 150 demonstration runs | The runner holds Ctrl-C until the write ends, then cleans up. `test_ctrl_c_at_any_system_call_leaves_nothing_behind` |
| The runner printed a traceback or used the wrong exit code when standard output was closed, standard error was full or a process could not start | All three now give the documented result. `test_a_missing_standard_output_exits_2` |
| Two parts of the PASS check, the output bytes and the empty standard error, had no failing case | `test_a_wrong_answer_fails_and_exits_1` now covers all three parts. |
| Exclusive file creation, removal of a partly written file, the time limit and links higher in the path were untested | Tests added. |
| The documents called every drive in the reserve "flagged", although a hot drive is flagged and not reserved | The text now names the four reasons. |
| The README said that a flat trend always gives null, which is wrong at 100 percent wear | Corrected. |
| `-0` was accepted without a stated decision | It stays accepted as the JSON integer zero. `test_minus_zero_is_the_integer_zero` |
