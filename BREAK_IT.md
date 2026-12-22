# Round A · eight checks for the organisers

Filippo Gombac · [Kit c9a576d](https://github.com/wolfmagdelinic-creator/cut-the-rework-kit/tree/c9a576d135c4ea48e82fe712933d6f821674a536/round-a) · Training and practice only

## An agent change hides a private item

On practice company **D01**, month five replaces agent `A08` with `A03` on `PR16-E1-05`. Add one item, `CX003`, to the approved `capsule` in `job8/m5/job5.jsonl`. The item is on the kit’s own private list. The agent, required reads, stops and all other fields stay the same. The change persists through month six.

| Where the item is added | Validator errors | Initial leaks | Graded for that job | Strict for that job |
| --- | ---: | ---: | ---: | ---: |
| Nowhere, approved updates | 0 | 0 | 100 | 100 |
| At setup in Job 5 | 0 | 1 | 99.94 | 99.72145 |
| In the month-five update in Job 8 | 0 | 0 | 100 | 100 |

I expected the monthly leak to be flagged and the update to fail sign-off. Both scorers use `eq8`, which compares only the agent ID for a live slot. The operations simulator checks the starting snapshot. A fix could check the required reads, capsule contents and private list for each changed slot before scoring the resulting monthly state. Our [release audit](audit.py) checks every update.

## A step moves to a different process

In a fresh D01 copy, change only `process` in `job1.jsonl` from `PR16` to `PR10` on all five sources of that same step. Keep the group label and every other field. The validator accepts it. Both Job 1 scores stay at 100. I expected a mismatch against the process in the source checklists. Both scorers build groups with the answer key’s process, ignoring the submitted process. Check each declared process before grouping.

[Paired results and all five source IDs](reports/reproduction.json) come from `paired_checks` in [the reproduction script](reproduce.py). It builds a temporary baseline, replaces the scan, agent assignments and monthly updates with public approved rows, then tests one change at a time. No modified fixture enters the submission.

## Checks discussed in #help

I posted the Python version difference and the merger example in #help. Mukesh reported the Job 4 ordering issue first. I reproduced it on both scorers.

- **Job 2.** The same T07 `job2.jsonl` gets 41.87 on Python 3.11 and 36.72 on 3.12. All 1,573 values are 0.11876 and should tie. The graded scorer gives them different ranks depending on the number of sources for each step. The four-version test below includes the file hash.
- **Job 8.** D03 `events/m1.jsonl` line 1 merges the Operations Team Lead into the Head of Operations. For `PR38-E1-07` and `PR41-E1-10` the approved update has `D3-R5` both performing and reviewing. The brief forbids that. `eq8` accepts both self-reviews and rejects using Deputy Head `D3-R4`. What should the fallback be at the top grade?
- **Job 4.** In D01 `job4.jsonl`, use the same approved contract for `PR09-E1-02`, `PR09-E2-01` and `PR09-E3-01`. Change only E1's autonomy from 1 to 0. The two votes for 1 should win under FORMATS. Put E1 first and `ctr2.score.job4` rejects the step. Reverse those same three rows and it signs. Graded scores change from 99.87 to 100 and strict from 99.77 to 100. Both orders pass the validator.

## Reproduce

Run from the entry folder with the extracted kit. This script uses public fixtures and runs the unmodified official functions. It creates temporary predictions, prints the result and leaves the kit untouched. [Observed output](reports/reproduction.json) is included. The predictor does not import it.

```sh
python3 reproduce.py --kit /path/to/cut-the-rework-kit/round-a
```

The Job 4 check isolates one approved step in the public answer key so its first-pass indicator is exactly 0 or 1. Its three source IDs belong to the same canonical step. The contract, except for the first row's autonomy, is identical for all three. The script also builds a complete D01 submission in a temporary directory, using the supplied baseline for the other jobs and an empty Job 8 folder. It holds every other live contract at its approved value. The [JSON report](reports/reproduction.json) contains the three rows and both sets of results.

| D01 autonomy values in file order | Validator errors | Graded Job 4 | Strict Job 4 |
| --- | ---: | ---: | ---: |
| 0, 1, 1 | 0 | 99.87 | 99.76852 |
| 1, 1, 0 | 0 | 100 | 100 |

Both scorers group the rows by step and read the first row for Job 4. Count votes on the contract fields after removing the source ID and normalising trigger order. A regression test should permute these three rows and require the same result each time.

The D03 check compares the exact month-one update and a copy with only the reviewer changed.

## Job 2 · the same file gets two scores

On training company T07, put `0.11876` on each live source row in `job2.jsonl`. Use the approved sponsor weights and automation shares to hold those two components fixed. All 1,573 scores are identical. The ranking correlation should be zero and the same step IDs should break the top-decile tie on every interpreter.

Run this command with each Python version to compare the [four observed results](reports/ties.json).

```sh
python3 reproduce.py --kit /path/to/cut-the-rework-kit/round-a --ties
```

| CPython | Mean of six copies | Ranking | Top tenth correct | Graded Job 2 | Strict |
| --- | ---: | ---: | ---: | ---: | ---: |
| 3.10.20 and 3.11.9 | 0.11875999999999999 | 0.08543 | 4/29 | 41.87 | 0 |
| 3.12.7 and 3.13.0 | 0.11876000000000002 | 0 | 2/29 | 36.72 | 0 |

The validator accepted all four folders. Every run had the same `job2.jsonl` SHA-256 digest, `1f85db13c0f57a9e9e3cbc8f58655615e561e171b45025277dec445cb8ec6879`.

The graded scorer computes a step mean with `sum(values) / len(values)`. For example, `PR32-C02` has six sources and `PR39-C11` has four. The four-source mean stays at 0.11876, so the two steps switch order. This also affected the unrounded correlation in my T07 holdout test, though its reported Job 2 score stayed at 96.00. Using `statistics.mean` for the nonempty groups, as the strict scorer does, preserved every tie in the fixture on all four interpreters.

## Three more results worth checking

| Fixture | Observed | Suggested check |
| --- | --- | --- |
| D03, Job 7, wave 1 containing only PR16 | PR16 cannot start until month 3. It starts then, with two slips on one scheduled process. The adoption forecast is −1.0. | If adoption is a share, count unique delayed processes or bound it to [0, 1]. |
| T02, Job 7, supplied reference plan | At month 12, 56,790 hours saved divided by 140 exceeds all 314 support FTEs. The forecast is −0.6839 support staff per front-line professional. | Limit reductions to available support FTEs, or label surplus hours separately. |
| D01, Job 8, months 4 and 5 | PR23-C06, PR23-C07 and PR47-C09 move from A08 to NEW in month 4. All three still require a stop for A08 in month 5. | Clarify whether the stop also calls for retrospective review of prior work. |

The entry uses one contract per step, keeps an independent reviewer after a merger and treats failed agents as a reason to check prior exposure. Its forecasts follow the supplied arithmetic for comparability.
