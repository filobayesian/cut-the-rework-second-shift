# Second Shift

**Filippo Gombac · Cut the Rework 2 · Round A**

Luca loses his clearance. The model knows who is eligible to replace him. What it doesn’t know is whether to move another qualified teammate too.

## One decision worth remembering

At Kestrelgate, four staffing policies agree on an old calculation request. Replaying that approval teaches the model nothing about which policy Technology follows. An old reconciliation request is different. Only the policy that favours development reproduces the chosen team and the instruction to consult across entities.

That distinction matters a month later. Without approval history the model moves two people. With the reconciliation decision, **Tavita replaces Luca and both Noors stay**. The model also calls for consultation. The whole update matches the practice answer. [Try all eight combinations of the three past approvals](reports/walkthrough.html) in the offline replay.

## How I built it

I trained one structured model on 14 synthetic companies. Repeated links between checklists, instructions and logs help it read unfamiliar words. Seven decision trees and a staffing ranker turn the evidence into choices. At a new company I compare plausible policies on cases where they would have made different decisions.

The same evidence travels between jobs. On a paper step, the log can be missing altogether. A signed priority score narrows the possible volumes. An approved automation share constrains the total minutes. In the standalone practice test, those constraints retained the real volume for **68 of 68** live paper steps, but identified just **25** uniquely. The planner uses the remaining possibilities to estimate workload.

## What changed the score

| Four practice companies · corrected kit | Points / 90 |
| --- | ---: |
| Kit baseline | 47.04 |
| Fitted model without context | 73.57 |
| With employee context | 78.70 |
| With employee context and 12 corrections | 79.25 |
| With full history | **87.76** |

Full history adds several sources together. Even then, the policies disagreed about 32 of 120 live teams. I got 16 of those right and **all 88** where they agreed. No selected performer failed a gate.

Second Look independently checked the drafts, matching **678 of 680** decisions and every required correction. Both false returns were priority comparisons. The operating simulator reported 100% compliance and 7.9 returns per 100 runs. After a merger I chose a deputy to prevent self-review. The organisers [excluded the two faulty reference steps](BREAK_IT.md). The [same predictions](reports/rescore.json) gained 0.20 points on the corrected kit.

The model runs offline on CPU and uses zero language-model tokens. The organisers determine the hidden scores and ten cost points. [Reproduce the results](README.md)
