# Round A · five checks for the organisers

Filippo Gombac · [Kit c9a576d](https://github.com/wolfmagdelinic-creator/cut-the-rework-kit/tree/c9a576d135c4ea48e82fe712933d6f821674a536/round-a) · Training and practice only

## Short message for #help

> I found an order-dependent Job 4 score on D01. In `job4.jsonl`, use the same approved contract for `PR09-E1-02`, `PR09-E2-01` and `PR09-E3-01`. Change only E1's autonomy from 1 to 0. The two votes for 1 should win under FORMATS. Put E1 first and `ctr2.score.job4` rejects the step. Reverse those same three rows and it signs. Graded scores change from 99.87 to 100 and strict from 99.77 to 100. Both orders pass the validator. Could you apply the majority rule consistently?
>
> Separately, D03 `events/m1.jsonl` line 1 merges the Operations Team Lead into the Head of Operations. For `PR38-E1-07` and `PR41-E1-10` the approved update has `D3-R5` both performing and reviewing. The brief forbids that. `eq8` accepts both self-reviews and rejects using Deputy Head `D3-R4`. What should the fallback be at the top grade?

## Reproduce

Run from the entry folder with the extracted kit. This script uses public fixtures and runs the unmodified official functions. It creates temporary predictions, prints the result and leaves the kit untouched. [Observed output](reports/reproduction.json) is included. The predictor does not import it.

```sh
python3 reproduce.py --kit /path/to/cut-the-rework-kit/round-a
```

The first check isolates one approved step in the public answer key so its first-pass indicator is exactly 0 or 1. Its three source IDs belong to the same canonical step. The contract, except for the first row's autonomy, is identical for all three. The script also builds a complete D01 submission in a temporary directory, using the supplied baseline for the other jobs and an empty Job 8 folder. It holds every other live contract at its approved value. The [JSON report](reports/reproduction.json) contains the three rows and both sets of results.

| D01 autonomy values in file order | Validator errors | Graded Job 4 | Strict Job 4 |
| --- | ---: | ---: | ---: |
| 0, 1, 1 | 0 | 99.87 | 99.76852 |
| 1, 1, 0 | 0 | 100 | 100 |

Both scorers group the rows by step and read the first row for Job 4. Count votes on the contract fields after removing the source ID and normalising trigger order. A regression test should permute these three rows and require the same result each time.

The D03 check compares the exact month-one update and a copy with only the reviewer changed.

## Three more results worth checking

| Fixture | Observed | Suggested check |
| --- | --- | --- |
| D03, Job 7, wave 1 containing only PR16 | PR16 cannot start until month 3. It starts then, with two slips on one scheduled process. The adoption forecast is −1.0. | If adoption is a share, count unique delayed processes or bound it to [0, 1]. |
| T02, Job 7, supplied reference plan | At month 12, 56,790 hours saved divided by 140 exceeds all 314 support FTEs. The forecast is −0.6839 support staff per front-line professional. | Limit reductions to available support FTEs, or label surplus hours separately. |
| D01, Job 8, months 4 and 5 | PR23-C06, PR23-C07 and PR47-C09 move from A08 to NEW in month 4. All three still require a stop for A08 in month 5. | Clarify whether the stop also calls for retrospective review of prior work. |

The entry uses one contract per step, keeps an independent reviewer after a merger and treats failed agents as a reason to check prior exposure. Its forecasts follow the supplied arithmetic for comparability.
