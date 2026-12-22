# Second Shift

**Cut the Rework 2 · Round A · Filippo Gombac**

One structured model for all eight jobs and draft review. On four practice companies it scored **87.46 out of 90**, up from **46.98** for the kit baseline. The organisers score the 18 hidden companies and award ten additional points for cost.

[One-page write-up](WRITEUP.md) · [Interactive scorecard](reports/scorecard.html) · [Submission](submission/) · [Scorer and simulator findings](BREAK_IT.md)

[![Practice results by job, with a breakdown of the 2.54 points left and the 120 live staffing requests](reports/scorecard.png)](reports/scorecard.html)

Open `reports/scorecard.html` locally to switch runs, compare the two scorers and see the company checks. It is self-contained and works offline.

## Reproduce the entry

Use Python 3.10 or later. The recorded run used CPython 3.11.9 on macOS arm64. Everything, including fitting, uses the Python standard library. The entry needs no model download, API key, GPU, external service or package installation.

From the root of this repository, fetch the [public kit](https://github.com/wolfmagdelinic-creator/cut-the-rework-kit/tree/c9a576d135c4ea48e82fe712933d6f821674a536/round-a) at the measured revision.

```sh
git clone https://github.com/wolfmagdelinic-creator/cut-the-rework-kit.git .kit
git -C .kit switch --detach c9a576d135c4ea48e82fe712933d6f821674a536
KIT="$PWD/.kit/round-a"
python3 rebuild.py --kit "$KIT" --out fresh-build --check
```

The last command checks the eight archive hashes, unpacks a temporary kit, fits the model, runs the tests, scores the baseline and all practice variants, refits 14 times, runs the robustness tests and generates all 15 submission folders in fresh interpreters. It validates the results, replays the ten distinct variants and compares predictions, fitted parameters, the scorecard and six deterministic reports with this release. Use an empty output directory. Machine-specific timing records are allowed to vary.

### Individual commands with an extracted kit

If you already extracted the kit, set `KIT` to its `round-a` directory. Otherwise use the kit’s extraction command after verifying the hashes.

```sh
python3 - "$KIT" <<'PY'
import sys
from pathlib import Path
from rebuild import unpack

kit = Path(sys.argv[1])
unpack(kit, kit)
PY
```

Run the headline arm and both official practice scorers.

```sh
python3 run.py --data "$KIT/data/dev" --out predictions/dev
PYTHONPATH="$KIT" python3 -m ctr2.score --set "$KIT/data/dev" --subs predictions/dev
PYTHONPATH="$KIT" python3 -m ctr2.score_b --set "$KIT/data/dev" --subs predictions/dev
```

Run a single company, regenerate the full package, or validate the checked-in submission.

```sh
python3 run.py --data "$KIT/data/round_a/R01" --arm full --out predictions/R01
python3 export.py --data "$KIT/data/round_a" --out fresh-release
python3 audit.py --kit "$KIT" --root . --replay
ROUND_A_KIT="$KIT" python3 -m unittest discover -s tests -v
```

The [run declaration](run.json) lists the model components and the [cost record](cost.json) includes individual timings. The CLI runs independent companies on up to six CPU workers. Each company’s decisions and monthly updates run in order. Pass `--workers 1` to `run.py` or `export.py` for serial execution.

| Headline run on the same Mac | Wall time for 18 companies | Wall time divided by 18 |
| --- | ---: | ---: |
| Six workers | 0.507 s | 28.1 ms |
| One worker | 1.731 s | 96.2 ms |

Both timings include startup and writes. The six-worker result measures throughput across the batch. The exporter checks that a separate serial run produces identical files. The [final CPU fit](reports/training.json) took 1.85 seconds. Training GPU hours and language-model tokens in and out were zero. Simulator tokens measure the downstream agents’ workload. The organisers determine the official L4 cost score.

## What was measured

Both [official scorers](https://github.com/wolfmagdelinic-creator/cut-the-rework-kit/blob/c9a576d135c4ea48e82fe712933d6f821674a536/round-a/JUDGING.md) favour Second Shift on each job and on review. The strict scorer has a separate sign-off test for each job and no headline total.

| Practice % | Kit graded | Second Shift graded | Kit strict | Second Shift strict |
| --- | ---: | ---: | ---: | ---: |
| 1. Scan | 90.24 | 100.00 | 81.60 | 100.00 |
| 2. Hotspots | 62.32 | 93.72 | 41.23 | 88.57 |
| 3. Unify and sort | 63.04 | 99.32 | 74.75 | 99.72 |
| 4. Work contracts | 53.59 | 97.54 | 26.17 | 95.69 |
| 5. Agent slots and capsules | 79.58 | 100.00 | 0.00 | 100.00 |
| 6. Staff and upskill | 54.81 | 91.25 | 25.00 | 83.33 |
| 7. Transformation plan | 56.02 | 98.30 | 0.00 | 100.00 |
| 8. Monthly updates | 4.63 | 95.96 | 5.96 | 96.45 |
| Draft review | 48.28 | 99.38 | 69.12 | 99.56 |

On practice, **677 of 680 draft verdicts** matched, including every required correction. All four plans passed all four sponsor checks. No control was lost and the kit found zero capsule leaks. The operating model reports 7.9 returns per 100 runs, 100% compliance and 553.8 tokens per run. These match its approved setup at the precision reported in the [practice results](reports/dev.json).

### What the comparisons isolate

| Prediction inputs | Practice / 90 | Interpretation |
| --- | ---: | --- |
| `off` | 73.34 | No context folder. New employees’ style events are masked. |
| `on` | 78.36 | Adds working style, development goals and presentation items. |
| `full` | **87.46** | Adds past approvals, corrections and sponsor decisions. |
| `untrained` | 74.64 | Same decoder with full inputs and [pre-fit defaults](shift/initial.py). The fitted model file is never loaded. |
| `card_off` | 87.46 | Full inputs except the card. Its numerical defaults coincide with rules already available to the decoder. |

The five correction runs use human context and exactly the first 0, 1, 3, 6 or 12 decisions. They withhold both the approved-job files and separate sponsor history. Scores were **78.36, 78.59, 78.59, 78.59 and 78.91**. The full run then adds several sources of evidence at once.

Only seven of 25 departments had a uniquely identified staffing profile. The surviving profiles still proposed the same team on 88 of 120 requests. All 88 matched. Of the 32 disputed teams, 16 matched. Overall, 104 teams and 98 complete plans were correct. A separate public-data diagnostic supplies the true profile to the ranker and reproduces all 176 practice staffing rows across live, history and review. That diagnostic is confined to [benchmark.py](benchmark.py). The predictor never receives the profile label.

### Further checks

- [Leave one company out](reports/holdout.json) averaged **87.62/90**. Each fold fits parameters on the other 13 companies. I developed the model structure using the training set and iterated on practice, so this is a robustness check on familiar generators.
- [Standalone jobs](reports/standalone.json) use a local proxy for the job-alone format. Each practice company receives the approved earlier files in a temporary directory, with no answer folder. Standalone Job 3 scored **100% on both scorers** on all four practice companies and in [all 14 held-out training folds](reports/holdout.json). On practice, Job 8 rose from 95.96 to 98.50 graded.
- [Vocabulary stress](reports/stress.json) retained one verb, noun and instruction example per class, renamed the nine system-specific fields and shuffled their order. All five seeds scored 87.46/90. Real wording changes may be harder.
- [Release audit](reports/audit.json) covers 18 companies across 15 folders, including five fresh repeats. The official validator accepted **270/270**. The audit covered **3,660 files**, replaying 180 distinct predictions and comparing repeats by path and content. All five repeats matched the headline byte for byte. The audit also checks staffing gates, contract roles, allowed context, chronology and forecasts against the kit simulator on inferred inputs. This verifies consistency and format. The hidden answer keys are unavailable.
- **Portability.** The 18 headline predictions matched byte for byte on CPython 3.10, 3.11, 3.12 and 3.13. All 3,660 files matched between 3.11 and 3.13. The reports retain the official job scores and round additional per-company diagnostics to five decimal places. The [T07 example](BREAK_IT.md) shows why even the official grader can differ across interpreters.

## How the model works

1. **Read the work.** [The alias graph](shift/lexicon.py) links checklist names to instruction nouns, then verbs to logged actions for the same object, process and entity. [The scan](shift/scan.py) reconciles conflicting owners, orders, hand-offs, controls and notes. Inverting count truncation gives an interval for each error rate.
2. **Learn policies.** [Training](train.py) uses the 14 public training companies to fit instruction templates, dependency directions, sponsor profiles, policy priors, seven small classification trees and the staffing ranker. At prediction time [sponsor ranking](shift/hotspots.py) fits historical scores, estimates priorities under uncertainty and tests whether shortlisted steps stay hot across plausible sponsors. [Contract and agent selection](shift/process.py) compares policies on approvals that would change under each interpretation. On standalone Job 3, the approved Job 2 forecast can resolve a tie. For each fully logged process, the model checks which policies reproduce its automation share, weighted by minutes and volume. It changes a preference only when all compatible policies agree and history has left it open. The deadline tree compares each wait with the upper quartile of waits for steps requiring sign-off. Adding ordinary tasks leaves that threshold unchanged.
3. **Choose people.** [Staffing](shift/staff.py) checks mixed-format dates, availability, refusals, clearances and waivers. Pairwise training comparisons set the weights on five Maya features. Each additional performer changes team fit. Past decisions constrain the approver type. The ordering of development actions breaks otherwise equal fits. Ties during a change favour an eligible incumbent.
4. **Schedule and update.** [Planning](shift/plan.py) compares six monthly knapsack schedules under the inferred dependencies and regulatory limit. [Event handling](shift/events.py) processes each month in order and emits changed rows and stops. A failed agent prompts a check of prior exposure, including work moved to a new system. The [prediction path](shift/predict.py) judges drafts without feeding proposals back into the chain.

### Limits and choices

The model assumes repeated vocabulary anchors and a stable catalogue of preferences. For unfamiliar dependency wording it uses the usual parent-before-child catalogue order learned from training. Work reported only in notes can lack volume, timing and evidence. The model uses a conservative evidence requirement, keeps possible deadline triggers and uses a supplied upstream forecast to narrow workload estimates where possible.

The entry retains the simulator’s arithmetic even when projected savings exceed all support hours. One headline forecast consequently has a negative staffing ratio. In practice that would indicate surplus capacity. The entry always keeps reviewer and performer separate, including the D03 conflict documented in [the eight checks for organisers](BREAK_IT.md). It asks no approver questions.

## Provenance

I built Second Shift with Codex assistance. [First Shift](https://github.com/filobayesian/cut-the-rework-first-shift) is the independent weekend staffing entry. This repository contains the Round A source, fitted model, permitted vocabulary, reports and predictions. It excludes company input archives and answer folders. The predictor reads the selected company’s permitted files and the local model. The pre-fit run uses the public vocabulary directly. There are no hosted inference calls or external tool calls.

Released under [Apache 2.0](LICENSE). See [NOTICE](NOTICE) for WORK-SELF attribution.
