# Round A · five findings the organisers reproduced

Filippo Gombac · [Original tests](https://github.com/filobayesian/cut-the-rework-second-shift/blob/d4d335fdcd0b89d204b722ab2120583f4720b25b/BREAK_IT.md) · [Corrected kit b668d37](https://github.com/wolfmagdelinic-creator/cut-the-rework-kit/commit/b668d37d23a49331a94f2222d758c65b9df4c8cd) · [Two follow-up cases](FOLLOW_UP.md)

The organisers reproduced all five findings. They changed how the scorers handle ties, self-review, private items in monthly changes and incorrect process IDs. They asked entrants to keep the current adoption calculation for Round A.

The first four rows show **graded / strict** scores for one controlled change at a time. The last row shows the simulator’s forecast. These synthetic tests use public practice or training companies. They are separate from the [actual practice run](reports/rescore.json), which rose from **87.56 to 87.76 out of 90** on identical predictions.

| Test | Original kit | Corrected kit |
| --- | ---: | ---: |
| Job 2 · Identical priorities on T07 | 41.87 or 36.72 / 0 | 37.59 / 0 |
| Job 8 · Deputy reviews both disputed steps on D03 | 94.70 / 96.15385 | 100 / 100 |
| Job 8 · Private item at the D01 handover | 100 / 100 | 99.65 / 98.94737 |
| Job 1 · Five sources moved to the wrong process on D01 | 100 / 100 | 99.96 / 99.80008 |
| Job 7 · D03 adoption forecast | −1.0 | −1.0 |

## A leak can disappear before the handover

[![Month four shows a private item in A08’s capsule. Month five has a clean replacement. Both scorers give 100 while the independent audit blocks the disclosure.](reports/privacy.png)](reports/walkthrough.html#privacy)

**Try the timing test.** Download [the offline walkthrough](reports/walkthrough.html), open **Privacy test**, then switch from **Before handover** to **At handover**. D01 assigns A08 to `PR16-E1-05` before A03 takes over in month five. Neither agent may receive `CX003`.

When the item arrives with A03, both corrected scorers deduct points. When it arrives a month earlier, A08 receives it and the subsequent clean assignment overwrites it before either scorer checks that step. Both scores stay at 100. A clean replacement cannot undo the disclosure. Our [audit](audit.py) checks every update as it arrives.

The other follow-up concerns Job 1. Moving the five sources of `PR16-C06` from `PR16` to `PR10` now costs points. Replacing all 2,326 process IDs with JSON `null` still scores 100 on both methods. [Exact rows, controls and command](FOLLOW_UP.md) · [Audit tests](tests/test_boundaries.py). These two cases have been reported separately.

## Who reviews after a merger?

D03’s first event merges the Operations Team Lead into the Head of Operations. For `PR38-C07` and `PR41-C09`, the reference then names `D3-R5` as both performer and reviewer. The organisers confirmed that these reference rows were wrong and excluded the affected steps for everyone. Second Shift keeps the deputy, `D3-R4`, as reviewer.

Starting from approved changes, I switched the first reviewer, then the second, then both. All three variants score 100 on both corrected scorers. As a control I changed the reviewer on a separate, valid contract, `PR35-C03`. Scores fell to **97.03 / 98.00**. The exemption is specific to the disputed steps.

## Every priority ties on six Python versions

On training company T07 I set all 1,573 live source scores to `0.11876`, holding sponsor weights and automation shares at their approved values. Steps have two to six sources. The original graded scorer used `sum(values) / len(values)`. Tiny differences between the computed means changed both ranking and the top tenth.

| CPython | Original graded Job 2 | Corrected graded Job 2 | Corrected ranking | Corrected top tenth |
| --- | ---: | ---: | ---: | ---: |
| 3.10.20 and 3.11.9 | 41.87 | 37.59 | 0 | 3/29 |
| 3.12.7, 3.13.0, 3.14.9 and 3.15.1 | 36.72 | 37.59 | 0 | 3/29 |

The corrected mean is `0.11876` at every group size. The strict score stays at zero. The [six runs](reports/ties.json) include the identical file digest and the results for each group size.

## Why the forecast can be negative

In D03, schedule just `PR16` in wave one. It can start only in month three. That gives two slips for one scheduled process, so the kit returns `1 − 2 / 1 = −1`. The organisers kept this formula for Round A to preserve submitted forecasts. Second Shift uses it unchanged.

A separate T02 reference plan illustrates a different issue. Month twelve saves 56,790 hours. Dividing by 140 exceeds all 314 support positions, yielding a staffing ratio of −0.6839. In an operational forecast I would report the surplus capacity separately.

## Two other checks

- **Contract votes.** Mukesh reported that the first source could overrule the majority. On D01, reversing three votes for the same contract used to change the result. The corrected scorers give 100 in both orders, `0, 1, 1` and `1, 1, 0`.
- **Prior exposure.** D01 moves three steps off A08 in month four. The month-five reference still requires stops on `PR23-C06`, `PR23-C07` and `PR47-C09`. The model checks previous assignments when an agent fails.

## Reproduce the checks

From the repository root with the [corrected kit extracted](README.md#individual-commands-with-an-extracted-kit), run

```sh
python3 reproduce.py --kit "$KIT"
python3 reproduce.py --kit "$KIT" --ties
python3 reproduce.py --kit "$KIT" --follow-up
```

[Measured cases](reports/reproduction.json) · [Follow-up results](reports/follow_up.json) · [Test code](reproduce.py) · [Regression tests](tests/test_scoring.py) · [Compare both kit versions on the same predictions](README.md#compare-the-two-scorers-before-and-after-the-correction)

Each test uses temporary files. None of the altered rows enter the submission.
