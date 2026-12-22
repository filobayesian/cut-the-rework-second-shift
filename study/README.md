# Which approvals are worth reading?

The [staffing replay](../reports/walkthrough.html) shows why the old calculation request teaches us so little. Every staffing policy would have approved the same plan. In the intake case, the policies predict three different plans. The signed decision singles out the one that favours development.

Can the model identify useful examples **before** it sees what the approver decided?

## Choose four of eight

Each public company has eight historical staffing requests and 30 live ones. We took the four staffing policies from [Second Shift](../shift/staff.py) and predicted what each would do. A past request gets more weight if it separates policies that would choose different teams for many live requests in that department. Repeating the same distinction earns no extra weight.

| Historical approvals per company | Practice teams correct / 120 | Practice plans exact / 120 | Held-out teams correct / 420 | Held-out plans exact / 420 |
| --- | ---: | ---: | ---: | ---: |
| None | 95 | 75 | 348 | 316 |
| First four by request ID | 101 | 95 | 359 | 335 |
| Random four, exact mean | 100.36 | 89.50 | 362.43 | 340.21 |
| **Four chosen from predicted disagreements** | **104** | **95** | **374** | **358** |
| All eight | 104 | 98 | 376 | 363 |

We tested every one of the 70 four-row subsets per company. The random row averages those results. Teams include the performers and reviewer. An exact plan also matches escalation, consultation and the ordered training actions. On practice, four chosen approvals reproduced every team from the eight-approval run, including its 16 mistakes. **Only three fields changed. All three were consultation decisions.**

## Stop when the remaining policies agree about the past

The second experiment reads one historical decision at a time. Within a department, use the request that minimises the expected number of decisions still needed, assuming equally likely policies. Keep policies consistent with the answer. Stop when no unread history can separate them. If an observed answer contradicts every remaining policy, read all the department’s approvals.

| Replay | Available staffing approvals | Selected in advance to separate all distinguishable pairs | Selected one at a time | Identical output files |
| --- | ---: | ---: | ---: | ---: |
| Four practice companies | 32 | 17 | 17 | 156 / 156 |
| 14 held-out training companies | 112 | 53 | 52 | 546 / 546 |
| 18 competition inputs | 144 | 69 | 65 | 244 / 244 |

For the last column the evaluator built fresh company folders with just the approvals selected one at a time. It also withheld **every** staffing row from the separate corrections file, including 68 on the competition inputs. Other jobs retained their usual evidence. Rerunning the unmodified model reproduced every output byte. The same policies survived in each department even in a separate check that excluded supplied upstream answers.

The model still needs the requests and employee context to propose alternatives. This experiment measures access to signed staffing decisions. It does not measure runtime savings. The 18 competition companies have no public answer key, so matching their submitted files establishes consistency only.

## Reproduce

Use the [extracted kit](../README.md#individual-commands-with-an-extracted-kit). Run from the repository root.

```sh
python3 -m unittest study.test_history
python3 -m study.history --kit "$KIT" --check
```

[Code](history.py) · [Results for all nine budgets](results.json) · [Tests](test_history.py)

For each public industry we refit on the 12 training companies outside it. The selector receives a temporary view without the approver folder, proposed drafts, events, answer keys or supplied jobs. The evaluator serves the historical responses it requests and checks public accuracy after predictions. The single model and original files from [the submitted revision](https://github.com/filobayesian/cut-the-rework-second-shift/tree/d4d335fdcd0b89d204b722ab2120583f4720b25b) serve as the reference for competition inputs.

This is an optional follow-up. The official learning curve still uses the first 0, 1, 3, 6 or 12 correction records in their original order.
