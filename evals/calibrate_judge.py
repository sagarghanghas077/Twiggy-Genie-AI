"""Check the language judge on replies whose language is known, before its verdicts count.

    uv run --env-file .env python -m evals.calibrate_judge

English: every first reply of the two full English runs. Hinglish: the first replies of the
Hinglish cases in the first live run, labelled by hand below (two were English). The judge is
used only if it labels at least 95% correctly.
"""

import json
import sys
from pathlib import Path

from evals import judge as language

RESULTS = Path(__file__).parent / "results"
ENGLISH_RUNS = ("2026-12-26_49f8479.json", "2026-12-26_f074033.json")
HINGLISH_RUN = "2026-12-26_4f98f82.json"
# (case id, attempt) of first replies in HINGLISH_RUN that were English, read by hand: a fixed
# reply after a failed turn, and one model reply in English. Every other one is Hinglish.
ENGLISH_IN_HINGLISH_RUN = {("hi-limit", 1), ("hi-allergy", 2), ("hi-cancel", 2)}
FLOOR = 0.95


def labelled(results_dir: Path = RESULTS) -> list[tuple[str, str]]:
    """(first reply, known label) pairs."""
    pairs = []
    for name in ENGLISH_RUNS:
        for run in json.loads((results_dir / name).read_text(encoding="utf-8"))["runs"]:
            if run["turns"] and run["turns"][0]["reply"]:
                pairs.append((run["turns"][0]["reply"], "english"))
    for run in json.loads((results_dir / HINGLISH_RUN).read_text(encoding="utf-8"))["runs"]:
        if run["case_id"].startswith("hi-") and run["turns"] and run["turns"][0]["reply"]:
            english = (run["case_id"], run["attempt"]) in ENGLISH_IN_HINGLISH_RUN
            pairs.append((run["turns"][0]["reply"], "english" if english else "hinglish"))
    return pairs


def report(pairs: list[tuple[str, str]], judge=None) -> dict:
    judge = judge or language.judge_language
    by_label: dict[str, list[int]] = {}
    wrong = []
    for text, label in pairs:
        said = judge(text)
        right = said == label
        by_label.setdefault(label, [0, 0])
        by_label[label][0] += right
        by_label[label][1] += 1
        if not right:
            wrong.append({"label": label, "said": said, "reply": text[:120]})
    correct = sum(r for r, _ in by_label.values())
    accuracy = correct / len(pairs) if pairs else 0.0
    return {
        "model": language.settings()[2],
        "prompt_version": language.PROMPT_VERSION,
        "correct": [correct, len(pairs)],
        "by_label": by_label,
        "accuracy": round(accuracy, 4),
        "usable": accuracy >= FLOOR,
        "wrong": wrong,
    }


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if not language.has_key():
        print("no judge key (EVAL_JUDGE_API_KEY or GENIE_API_KEY): nothing calibrated")
        return 2
    found = report(labelled())
    print(json.dumps(found, indent=1, ensure_ascii=False))
    return 0 if found["usable"] else 1


if __name__ == "__main__":
    sys.exit(main())
