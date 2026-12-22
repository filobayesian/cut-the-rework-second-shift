# Two more checks on the corrected Round A kit

Filippo Gombac · Synthetic practice company D01 · [Kit b668d37](https://github.com/wolfmagdelinic-creator/cut-the-rework-kit/commit/b668d37d23a49331a94f2222d758c65b9df4c8cd)

Both original examples now lose points. I varied **when the private item arrives** and **whether a process ID is present**. These two variations still pass validation and get full marks on both scorers.

| One change from the approved rows | Job | Graded | Strict |
| --- | ---: | ---: | ---: |
| Clean setup and handover | 8 | 100 | 100 |
| Add CX003 at the month-five handover | 8 | 99.65 | 98.94737 |
| Repeat the clean A08 assignment in month four | 8 | 100 | 100 |
| Add CX003 to that month-four row only | 8 | **100** | **100** |
| Correct processes | 1 | 100 | 100 |
| Assign five sources of PR16-C06 to PR10 | 1 | 99.96 | 99.80008 |
| Set every process value to JSON null | 1 | **100** | **100** |

## Job 8 · A clean handover erases a prior leak

Append this row to D01’s approved monthly changes in `job8/m4/job5.jsonl`. It copies the current assignment for `PR16-E1-05` and adds only `CX003`, an item on the kit’s private list. Leave month five untouched.

```json
{"src":"PR16-E1-05","agent":"A08","reads":["client_record"],"capsule":["CX049","CX078","CX114","CX116","CX003"]}
```

A08 has the private item in month four. The approved A03 replacement removes it in month five. I expected the month-four update to fail.

The graded scorer checks this step starting in month five, when the reference first changes it. By then the clean replacement has overwritten the leak. The step also appears in the final affected set, so the early change avoids the unnecessary-change penalty. The strict scorer checks the final state. A privacy check on every submitted update **before** applying the next month would catch the disclosure. A recorded leak should survive a later clean replacement.

## Job 1 · A present field can still have no process

Keep all 2,326 approved non-history source rows in `job1.jsonl`. Replace only the value of `process` with JSON `null` on every row. Each key is still present. I expected validation to flag a missing process ID.

The validator checks for the key. Both scorers allow `None` as a match for the actual process. Requiring a non-empty ID from the process catalogue and checking it against the source would reject this case.

## Reproduce both with one command

From the Second Shift repository, with the [corrected kit](https://github.com/wolfmagdelinic-creator/cut-the-rework-kit/tree/b668d37d23a49331a94f2222d758c65b9df4c8cd/round-a) extracted, run

```sh
python3 reproduce.py --kit /path/to/cut-the-rework-kit/round-a --follow-up
```

[Measured output](reports/follow_up.json) · [Test code](reproduce.py) · [Independent audit tests](tests/test_boundaries.py)

The script runs the official baseline in a temporary directory, substitutes approved public rows for the affected jobs, and calls the unmodified validator and both scorers after each change. It checks that restoring the clean input restores the original result. Second Shift’s own audit rejects both changes. None of these test rows are submitted.
