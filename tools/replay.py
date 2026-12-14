"""Replay the fixed public-data pilot without internet, model weights, or SQLite."""
import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from gsi.forecast import forecast
from gsi.diagnostics import report as audit


def main():
    with (root / "examples" / "pilot.json").open(encoding="utf-8") as f:
        reports = json.load(f)
    for report in reports:
        scoring = forecast(report["weekly"])
        print(report["name"], "-", scoring["evaluated"], "weeks")
        for key in ("baseline_mae", "text_mae", "adaptive_mae"):
            print(f"  {key:16} {100 * scoring[key]:.3f} percentage points")
        print(" ", scoring["mode"], "-", scoring["note"])
        checks = audit(report["weekly"])
        b = checks["benchmark"]
        print(f"  {b['sampled']:,} of {b['matching']:,} matching reviews. "
              f"Sample minus Steam = {100*b['gap']:+.2f} percentage points")
        for group in checks["groups"]:
            c = group["comparison"]
            print(" ", group["label"], f"({c['n_a']} vs {c['n_b']})",
                  f"{100*c['gap']:+.2f} pp" if c["gap"] is not None else "n/a",
                  c["status"])


if __name__ == "__main__":
    main()
