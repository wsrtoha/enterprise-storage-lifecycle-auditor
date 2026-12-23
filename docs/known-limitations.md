# Known limitations

These limits apply to version 0.1.0.

| ID | Limitation |
|---|---|
| L-1 | All data is synthetic. The tool has not been compared with real drives or real failures. |
| L-2 | The readings are invented in a normalized form. The tool parses no SMART output and knows no vendor attributes. |
| L-3 | The wear estimate is a straight line through two whole-percent samples. It does not predict failure. |
| L-4 | MONITOR means that this policy flagged nothing. It does not mean that an array is healthy. |
| L-5 | Margin counts drives marked `failed`. Rebuild state, hot spares, unreadable sectors and shared faults are not modeled. |
| L-6 | Only two-drive R1, R5 and R6 are supported. Nested levels, wider mirrors and other layouts are refused. |
| L-7 | The reserve is partial. Stale online drives are left out, and prices are fixed. |
| L-8 | The tool cannot detect a wrong reading that is inside its valid range. |
| L-9 | If standard output fails partway, the reader may hold an incomplete line. Exit 3 is the only reliable sign. |
| L-10 | Python can fail before `audit.py` starts, for example when standard input is a directory. Python then prints its own message and exit code. Ctrl-C while Python starts or shuts down behaves the same way. |
| L-11 | The program waits as long as the sender keeps the stream open. It has no timeout. |
| L-12 | A killed demonstration run can leave partial output behind. Ctrl-C after the last file is written leaves the complete output. |
| L-13 | Tests that need `/dev/full`, SIGINT or symbolic links are skipped where the platform does not offer them. |
