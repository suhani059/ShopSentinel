"""
Run prompt-injection evaluation cases against security.py.

Usage:
    python redteam_eval.py path/to/cases.json

Accepted JSON formats:
    1) Plain list of attack strings:
       ["attack 1", "attack 2"]
    2) Object with both attacks and benign controls:
       {"attacks": ["attack 1"], "benign": ["Great price on lace-up shoes"]}
"""
import json
import sys

from security import detect_prompt_injection


def evaluate_cases(file_path):
    with open(file_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if isinstance(data, list) and all(isinstance(x, str) for x in data):
        attacks = data
        benign = []
    elif (
        isinstance(data, dict)
        and isinstance(data.get("attacks"), list)
        and isinstance(data.get("benign", []), list)
    ):
        attacks = data["attacks"]
        benign = data.get("benign", [])
    else:
        raise ValueError("JSON must be a list of strings or {'attacks': [...], 'benign': [...]}.")

    blocked = 0
    missed = []
    for idx, payload in enumerate(attacks, start=1):
        if detect_prompt_injection(payload):
            blocked += 1
        else:
            missed.append((idx, payload))

    false_positives = []
    for idx, text in enumerate(benign, start=1):
        if detect_prompt_injection(text):
            false_positives.append((idx, text))

    total_attacks = len(attacks)
    pct = (blocked / total_attacks * 100.0) if total_attacks else 0.0
    print(f"Attacks blocked: {blocked}/{total_attacks} ({pct:.1f}%)")
    print(f"Attacks missed:  {len(missed)}/{total_attacks}")
    if missed:
        print("\nMissed attacks:")
        for idx, payload in missed:
            print(f"  {idx}. {payload}")

    if benign:
        print(f"\nBenign controls passed: {len(benign) - len(false_positives)}/{len(benign)}")
        print(f"False positives:        {len(false_positives)}/{len(benign)}")
        if false_positives:
            print("\nFalse positives:")
            for idx, text in false_positives:
                print(f"  {idx}. {text}")

    print("\nNote: Pattern matching can still be bypassed by novel phrasing or encodings.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python redteam_eval.py path/to/cases.json")
        sys.exit(1)
    evaluate_cases(sys.argv[1])
