"""Initial conditions, before fitting. Only the public kit vocabulary is loaded."""

from pathlib import Path

from .data import load
from .process import POLICY

# From baselines/plain_code.py. These initialise the instruction recogniser.
CLEAR = ("otherwise return it", "pass when every field", "standard rule", "fixed checklist")
JUDGE = ("judgement", "weigh the context", "case by case", "needs experience")


def instruction(text):
    if any(w in text for w in CLEAR):
        return "clear"
    if any(w in text for w in JUDGE):
        return "judge"
    return "routine"


def parameters():
    """The same decoder with default policies, empirical ranks and equal Maya weights.

    A decision node has form [predicate, false branch, true branch]. The
    initial policies follow the public brief and the kit's plain-code defaults.
    """
    vocab = load(Path(__file__).resolve().parents[1] / "vocabulary.json")
    return dict(
        vocab=vocab,
        instructions={},
        volumes=[],
        errors=[0, 100],
        amendments=[0, 100],
        note_volume=None,
        note_minutes=None,
        cutoff=0.15,
        prior={k: 0.5 for k in POLICY},
        relations={},
        earlier_parent=0.5,
        sponsors={"uniform": [0.125] * 8},
        ranker=[1, 20, 20, 20, 20, 20, 0],
        trees={
            "keep": ["control", ["repeated", ["rekey", True, False], False], True],
            "mode": [
                "regulated",
                ["clear", "augment", ["paper", "automate", "augment"]],
                "humanize",
            ],
            "autonomy": [
                "humanize",
                ["automate", 1, ["amount", ["control", ["approval", 3, 2], 2], 2]],
                0,
            ],
            "evidence": [
                "regulated",
                ["control", ["judge", "any", "observed"], "certified"],
                "certified",
            ],
            "deadline": False,
            "studio": True,
            "policy": False,
        },
    )
