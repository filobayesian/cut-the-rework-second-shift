# Second Shift

**Cut the Rework 2 · Round A · Filippo Gombac**

One open model covers all eight jobs and draft review. It scored **87.76/90** on four practice companies with the corrected kit. The public baseline scored **47.04/90**. The operating simulator reported **100% compliance**. The organisers score the 18 competition companies and award up to ten additional points for cost.

**[Open the demo](https://filobayesian.github.io/cut-the-rework-second-shift/)** · [One-page write-up](WRITEUP.md) · [Second Look reviewer](REVIEW.md) · [Scorer checks](BREAK_IT.md) · [Submission](submission/) · [Run declaration](run.json)

**What changed on 22 December?** The [same 156 practice files](reports/rescore.json) went from 87.56 to 87.76. Only D03’s monthly updates gained points, from 90.94 to 95.86 on the graded scorer. The organisers excluded two steps where the reference assigned someone to review their own work. The [announced model and all 3,660 submission files](https://github.com/filobayesian/cut-the-rework-second-shift/tree/d4d335fdcd0b89d204b722ab2120583f4720b25b) are unchanged.

## Watch Primary tackle all eight jobs

**[Play the 96-second tour](https://filobayesian.github.io/cut-the-rework-second-shift/)** · [Download for offline use](https://github.com/filobayesian/cut-the-rework-second-shift/raw/refs/heads/main/docs/index.html) · [View the HTML](docs/index.html)

Start in **Submission** to follow Primary, the only model entered in Round A. Pause at Job 1 and select **Inspect records**. Follow a fee rule from practice company D01 into Job 3, then see who reviews the work and what the agent can read. The animation replays recorded decisions. The figures below the office show measured model times.

[![The Second Shift office shows the fee check beside the architecture graph, the reader input and its decision](reports/second-shift.png)](https://filobayesian.github.io/cut-the-rework-second-shift/)

- **Benchmarks → Submitted files** opens all 244 files in [submission/full](submission/full/) across the 18 competition companies. The appointment example follows one R01 approval from the scan to the agent assignment. The viewer contains our predictions with no hidden answers or grades.
- **Compare** adds two research experiments to the same moment in the replay. Choose **Try rewrite** to see how Qwen handles a new phrase, or jump to Job 6 to see how Continuous weighs staffing preferences. Only Primary produced the submitted files.

For offline use, open the downloaded `index.html` in a browser. In a clone, open `docs/index.html`. The demo runs without a server or any model downloads.

## Who replaces Luca?

When Luca loses his clearance, a single past decision keeps another teammate in place. Remove that approval, offer the reviewer a different priority or move a private item from month four to month five and compare the scores.

[![Interactive case study showing Luca leaving a three-person team and Tavita joining while both Noors stay](reports/walkthrough.png)](reports/walkthrough.html)

**[Get the interactive walkthrough](reports/walkthrough.html)** · **[Get the scorecard](reports/scorecard.html)**

On GitHub, choose **Download raw file** on either page and open the HTML file in a browser. In a clone, open the files directly from `reports/`. Both work offline with no server. The examples come from synthetic public practice company D01. The [replay generator](walkthrough.py) verifies the scenarios against fresh predictions before comparing them to the practice key.

**[Which approvals are worth reading?](study/)** Four selected approvals per company reproduced every practice team from the run with eight. Both got 104 of 120 right. A random four averaged 100.36. Only three decisions changed, all about consultation. This optional study leaves the [submitted model and predictions](https://github.com/filobayesian/cut-the-rework-second-shift/tree/d4d335fdcd0b89d204b722ab2120583f4720b25b) unchanged.

## Reproduce the entry

Use Python 3.10 or later. The recorded run used CPython 3.11.9 on macOS arm64. Everything, including fitting, uses the Python standard library. The entry needs no model download, API key, GPU, external service or package installation.

From the root of this repository, fetch the [corrected public kit](https://github.com/wolfmagdelinic-creator/cut-the-rework-kit/tree/b668d37d23a49331a94f2222d758c65b9df4c8cd/round-a) at the measured revision.

```sh
git clone https://github.com/wolfmagdelinic-creator/cut-the-rework-kit.git .kit
git -C .kit switch --detach b668d37d23a49331a94f2222d758c65b9df4c8cd
KIT="$PWD/.kit/round-a"
python3 rebuild.py --kit "$KIT" --out fresh-build --check
```

The last command checks the eight archive hashes, unpacks a temporary kit, fits the model, runs 64 tests, scores the baseline and all practice variants, refits 14 times, runs the robustness tests and generates all 15 submission folders in fresh interpreters. It validates the results, replays the ten distinct variants and compares predictions, fitted parameters, the scorecard, the staffing walkthrough and eight deterministic reports with this release. Use an empty output directory. Machine-specific timing records are allowed to vary.

### Compare the two scorers before and after the correction

This optional [comparison](rescore.py) runs the model once without access to the practice answer folders. It checks that the predictions keep the same digest across four scoring passes. It needs the earlier code archive as well as the corrected kit. With the clone above, run

```sh
git -C .kit show c9a576d135c4ea48e82fe712933d6f821674a536:round-a/kit_code.zip > original-kit-code.zip
python3 rescore.py --kit "$KIT" --original-code original-kit-code.zip --check
```

[Measured comparison](reports/rescore.json) · [Five findings and controls](BREAK_IT.md) · [Two follow-up cases](FOLLOW_UP.md)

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

Run the independent reviewer, predict one company, regenerate the whole package or validate the release.

```sh
python3 review.py --data "$KIT/data/dev" --out predictions/review --explain
python3 run.py --data "$KIT/data/round_a/R01" --arm full --out predictions/R01
python3 export.py --data "$KIT/data/round_a" --out fresh-release
python3 audit.py --kit "$KIT" --root . --replay
ROUND_A_KIT="$KIT" python3 -m unittest discover -s tests -v
```

The [run declaration](run.json) lists the model components and the [cost record](cost.json) includes individual timings. The CLI runs independent companies on up to six CPU workers. Each company’s decisions and monthly updates run in order. Pass `--workers 1` to `run.py` or `export.py` for serial execution.

| Headline run on the same Mac | Wall time for 18 companies | Wall time divided by 18 |
| --- | ---: | ---: |
| Six workers | 0.478 s | 26.6 ms |
| One worker | 1.581 s | 87.9 ms |

These are the original run times, including startup and writes. The six-worker result measures throughput across the batch. The exporter checks that a separate serial run produces identical files. The [final CPU fit](reports/training.json) took 1.69 seconds. Training GPU hours and language-model tokens in and out were zero. Simulator tokens measure the downstream agents’ workload. The organisers determine the official L4 cost score.

## What was measured

[![Four-company practice scores by job, the remaining 2.24 points and the 120 live staffing requests](reports/scorecard.png)](reports/scorecard.html)

Both [official scorers](https://github.com/wolfmagdelinic-creator/cut-the-rework-kit/blob/b668d37d23a49331a94f2222d758c65b9df4c8cd/round-a/JUDGING.md) favour Second Shift on each job and on review. The strict scorer has a separate sign-off test for each job and no headline total.

| Practice % | Kit graded | Second Shift graded | Kit strict | Second Shift strict |
| --- | ---: | ---: | ---: | ---: |
| 1. Scan | 90.24 | 100.00 | 81.60 | 100.00 |
| 2. Hotspots | 62.32 | 93.91 | 41.23 | 88.57 |
| 3. Unify and sort | 63.04 | 99.32 | 74.75 | 99.72 |
| 4. Work contracts | 54.29 | 97.54 | 27.03 | 95.68 |
| 5. Agent slots and capsules | 79.54 | 100.00 | 0.00 | 100.00 |
| 6. Staff and upskill | 54.81 | 91.46 | 25.00 | 83.33 |
| 7. Transformation plan | 56.02 | 98.39 | 0.00 | 100.00 |
| 8. Monthly updates | 4.64 | 97.35 | 6.02 | 97.79 |
| Draft review | 48.28 | 99.59 | 69.12 | 99.71 |

[Second Look](REVIEW.md) matched **678 of 680 practice verdicts and corrections**. It caught all 332 required returns. Its two false returns both concerned sponsor priorities. All four plans passed all four sponsor checks. No control was lost and the kit found zero capsule leaks. The operating model reports 7.9 returns per 100 runs, 100% compliance and 553.8 tokens per run. These match its approved setup at the precision reported in the [practice results](reports/dev.json).

### What the comparisons isolate

| Prediction inputs | Practice / 90 | Interpretation |
| --- | ---: | --- |
| `off` | 73.57 | No context folder. New employees’ style events are masked. |
| `on` | 78.70 | Adds working style, development goals and presentation items. |
| `full` | **87.76** | Adds past approvals, corrections and sponsor decisions. |
| `untrained` | 74.85 | Same decoder with full inputs and [pre-fit defaults](shift/initial.py). The fitted model file is never loaded. |
| `card_off` | 87.76 | Full inputs except the card. Its numerical defaults coincide with rules already available to the decoder. |

The five correction runs use human context and exactly the first 0, 1, 3, 6 or 12 decisions. They withhold both the approved-job files and separate sponsor history. Scores were **78.70, 78.93, 78.93, 78.93 and 79.25**. The full run then adds several sources of evidence at once.

Only seven of 25 departments had a uniquely identified staffing profile. The surviving profiles still proposed the same team on 88 of 120 requests. All 88 matched. Of the 32 disputed teams, 16 matched. Overall, 104 teams and 98 complete plans were correct. A separate public-data diagnostic supplies the true profile to the ranker and reproduces all 176 practice staffing rows across live, history and review. That diagnostic is confined to [benchmark.py](benchmark.py). The predictor never receives the profile label.

### Where errors enter the chain

The [standalone test](benchmark.py) constructs a temporary company for each later job, with only the approved earlier files and no answer directory. The regular chain uses the entry’s own earlier predictions. These public proxies reveal how much an earlier error costs. They do not predict the hidden score.

| Practice job | Chain graded | Standalone graded | Chain strict | Standalone strict |
| --- | ---: | ---: | ---: | ---: |
| 2. Hotspots | 93.91 | 93.91 | 88.57 | 88.57 |
| 3. Unify and sort | 99.32 | 100.00 | 99.72 | 100.00 |
| 4. Work contracts | 97.54 | 98.69 | 95.68 | 97.71 |
| 5. Agent slots | 100.00 | 100.00 | 100.00 | 100.00 |
| 6. Staff and upskill | 91.46 | 91.46 | 83.33 | 83.33 |
| 7. Transformation plan | 98.39 | 99.84 | 100.00 | 100.00 |
| 8. Monthly updates | 97.35 | 99.81 | 97.79 | 100.00 |

The largest graded gain came in monthly updates. Staffing did not improve when the earlier jobs were supplied. A separate diagnostic supplying the correct staffing preference did resolve the outstanding team choices.

[Forecast evidence](shift/workload.py) matters most when a step exists only in notes. Across [four practice companies](reports/standalone.json) and [14 held-out training companies](reports/holdout.json), 261 live steps lacked logs. With earlier jobs supplied, the feasible ranges retained the reference volume and error rate for all 261. They identified a unique volume for 113 and a unique error rate for 257.

### Further checks

- [Leave one company out](reports/holdout.json) averaged **88.11/90**. Each fold fits parameters on the other 13 companies. I developed the model structure using the training set and iterated on practice, so this is a robustness check on familiar generators.
- On [standalone Job 3](reports/standalone.json), both scorers gave 100% in every practice company and in all 14 held-out folds. [Independent reviewer checks](review_checks.py) reproduced all 3,050 exported verdicts and verified all 1,008 alternative hotspot proposals on the competition inputs.
- [Vocabulary stress](reports/stress.json) retained one verb, noun and instruction example per class, renamed the nine system-specific fields and shuffled their order. All five seeds scored 87.76/90. Real wording changes may be harder.
- [Release audit](reports/audit.json) covers 18 companies across 15 folders, including five fresh repeats. The official validator accepted **270/270**. The audit covered **3,660 files**, replaying 180 distinct predictions and comparing repeats by path and content. All five repeats matched the headline byte for byte. The audit also checks staffing gates, contract roles, allowed context, chronology and forecasts against the kit simulator on inferred inputs. This verifies consistency and format. The hidden answer keys are unavailable.
- **Portability.** Clean builds on CPython 3.10 through 3.15 reproduced the fitted model, the scorecard, the staffing walkthrough, eight deterministic reports and all 3,660 submitted files. The [constant-score test](BREAK_IT.md) also gave the same result on all six interpreters.

## How the model works

1. **Read the work.** [The alias graph](shift/lexicon.py) links checklist names to instruction nouns, then verbs to logged actions for the same object, process and entity. [The scan](shift/scan.py) reconciles conflicting owners, orders, hand-offs, controls and notes. Inverting count truncation gives an interval for each error rate.
2. **Learn policies.** [Training](train.py) uses the 14 public training companies to fit instruction templates, dependency directions, sponsor profiles, policy priors, seven small classification trees and the staffing ranker. At prediction time [sponsor ranking](shift/hotspots.py) fits historical scores, estimates priorities under uncertainty and tests whether shortlisted steps stay hot across plausible sponsors. [Contract and agent selection](shift/process.py) compares policies on approvals that would change under each interpretation. On standalone Job 3, the approved Job 2 forecast can resolve a tie. For each fully logged process, the model checks which policies reproduce its automation share, weighted by minutes and volume. It changes a preference only when all compatible policies agree and history has left it open. The deadline tree compares each wait with the upper quartile of waits for steps requiring sign-off. Adding ordinary tasks leaves that threshold unchanged.
3. **Choose people.** [Staffing](shift/staff.py) checks mixed-format dates, availability, refusals, clearances and waivers. Pairwise training comparisons set the weights on five Maya features. Each additional performer changes team fit. Past decisions constrain the approver type. The ordering of development actions breaks otherwise equal fits. A tie favours a qualified incumbent, then alignment with employee development goals. If a larger team would consume its only reviewer, an admissible expansion that keeps the reviewer and all performers takes priority.
4. **Schedule and update.** [Planning](shift/plan.py) compares six monthly knapsack schedules under the inferred dependencies and regulatory limit. [Event handling](shift/events.py) processes each month in order and emits changed rows and stops. A failed agent prompts a check of prior exposure, including work moved to a new system. The [prediction path](shift/predict.py) judges drafts without feeding proposals back into the chain.
5. **Check the draft.** [Second Look](shift/review.py) evaluates each proposed field separately. Both steps in a comparison share the same sponsor choice when they come from the same department. A team must pass the current gates before the reviewer asks whether any plausible policy supports it. The standalone command runs without a submission folder.

### Limits and choices

The model assumes repeated vocabulary anchors and a stable catalogue of preferences. For unfamiliar dependency wording it uses the usual parent-before-child catalogue order learned from training. Work reported only in notes can lack volume, timing and evidence. The model uses a conservative evidence requirement, keeps possible deadline triggers and uses a supplied upstream forecast to narrow workload estimates where possible. It fits plausible volumes and handling times jointly. For planning, a normal approximation uses the company’s aggregate rework rate to adjust uncertain volumes. It leaves signed workload estimates and eligibility rules in place.

The entry follows the Round A simulator’s arithmetic, including the adoption formula the organisers chose to retain. Projected savings can exceed all support hours. One headline forecast consequently has a negative staffing ratio. In practice that would indicate surplus capacity. The entry always keeps reviewer and performer separate, including the D03 conflict documented in [the scorer checks](BREAK_IT.md). It asks no approver questions.

## Provenance

I built Second Shift with Codex assistance. [First Shift](https://github.com/filobayesian/cut-the-rework-first-shift) is the independent weekend staffing entry. This repository contains the Round A source, fitted model, permitted vocabulary, reports and predictions. It excludes company input archives and answer folders. The predictor reads the selected company’s permitted files and the local model. The pre-fit run uses the public vocabulary directly. There are no hosted inference calls or external tool calls.

The [interactive demo](docs/index.html) is a self-contained snapshot separate from the model rebuild. It embeds the public predictions from [9c72e47](https://github.com/filobayesian/cut-the-rework-second-shift/tree/9c72e4787a16c535a5c0c6e772a6097fcf45f9e4), selected synthetic practice examples and recorded experiment results. The office draws original pixel art in code, inspired by [Pixel Agents](https://github.com/pixel-agents-hq/pixel-agents). Jersey 10 and Space Grotesk include their SIL Open Font Licences in the HTML.

Original code released under [Apache 2.0](LICENSE). See [NOTICE](NOTICE) for the WORK-SELF attribution, upstream licence and synthetic data terms.
