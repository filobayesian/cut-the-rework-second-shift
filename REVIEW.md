# Second Look

Second Look predicts approval or return for each draft. On a return it supplies the correction, or the failed staffing check. It shares Second Shift’s fitted parameters. It can run with no generated plans, submission directory or answer files.

## Run it

Use the extracted [Round A kit](README.md#reproduce-the-entry). The first command reviews the four practice companies. The second reviews your own proposals for one company.

```sh
python3 review.py --data "$KIT/data/dev" --out predictions/review --explain
python3 review.py --company "$KIT/data/dev/D01" --drafts my-drafts.jsonl \
    --out predictions/my-review --explain
```

With a custom file, use unique draft IDs and the [kit schema](https://github.com/wolfmagdelinic-creator/cut-the-rework-kit/blob/c9a576d135c4ea48e82fe712933d6f821674a536/round-a/FORMATS.md). The default draft file is skipped. Use a separate output directory. Only `planted.jsonl` belongs in the competition submission. The optional `evidence.jsonl` records the supporting checks and `comparisons.json` contains the Job 2 margins. All three are local files.

## How to read an explanation

Try these two lines in `my-drafts.jsonl`. Both proposals concern the same public priority comparison.

```jsonl
{"did":"finance","job":2,"key":["PR08-E1-02","PR19-E1-06"],"field":"hotter","value":"PR08-E1-02"}
{"did":"technology","job":2,"key":["PR19-E1-06","PR08-E1-02"],"field":"hotter","value":"PR19-E1-06"}
```

Second Look approves the first and returns the second with `PR08-E1-02` as its correction. Finance has historical scores. Technology has four plausible sponsor policies. Two put Finance first and two put Technology first. Reversing the pair changes the sign of the margin. It leaves the decision intact.

- **Net votes** counts the advantage of the left step over the right. Two steps in the same department share a sponsor choice.
- **Stable** means every individual vote survives the range of possible error and amendment counts. It says nothing about unanimity.
- **Band** is the median across training companies of the 95th percentile of absolute priority errors on logged live steps with known sponsor weights. The fitted tolerance is 0.01529.
- **Known sponsor decided** applies only to a stable, evenly split vote with both steps logged, one identified sponsor and a median gap no larger than the tolerance. Other ties use the main priority estimates and a stable identifier order.

The reviewer checks the evidence appropriate to each job. For staffing it first rejects failed gates and duplicate people. A team is plausible if a surviving policy selects it, even if the main submission picks another team. For a pilot, it checks prerequisites, regulation and size without scheduling the transformation. For events it classifies the cited record. Proposed values are never fed into the main chain.

## Public evaluation

| Source of drafts | Practice correct | Held-out correct |
| --- | ---: | ---: |
| Scan | 96 / 96 | 336 / 336 |
| Hotspots | 54 / 56 | 188 / 196 |
| Unify and sort | 148 / 148 | 491 / 491 |
| Work contracts | 146 / 146 | 486 / 486 |
| Agent slots | 120 / 120 | 431 / 431 |
| Staffing | 22 / 22 | 79 / 79 |
| Transformation plan | 44 / 44 | 153 / 154 |
| Monthly updates | 48 / 48 | 168 / 168 |
| **Verdict and correction** | **678 / 680** | **2,332 / 2,341** |
| Correctly returned and corrected | 332 / 332 | 1,144 / 1,149 |
| False returns | 2 | 4 |

The two practice errors were both on D02. In `DR031`, the truncated counts admit both orderings. In `DR044`, the sponsor vote splits and the gap exceeds the fitted band. Both drafts should have passed.

[Practice results](reports/dev.json) and [leave-one-company-out results](reports/holdout.json) separate raw counts from the official scores. The graded review score gives credit for agreement above chance and correct repairs. The strict score measures verdict agreement.

[The independent check](review_checks.py) hides the answer directory, compares the full verdicts to the main entry and offers each pair in both orders with both possible answers. Every one of the 252 public pairs kept the same winner. The [release audit](reports/audit.json) repeats this on 252 pairs from the competition inputs and matches all 3,050 exported verdicts. Those input checks establish consistency. Only the organisers hold the competition answer keys.
