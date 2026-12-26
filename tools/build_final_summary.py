#!/usr/bin/env python3
"""Build dataset/scenarios.json and dataset/alignment.csv from the measured runs."""
from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ORDER = ["s1-opening-hard", "s2-rain-normal-pause", "s3-longstreet-expert"]


def read_jsonl(path: Path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main():
    runs = []
    align_rows = []
    for run_id in ORDER:
        rd = ROOT / "dataset" / "runs" / run_id
        result = json.loads((rd / "result.json").read_text(encoding="utf-8"))
        meta = json.loads((rd / "capture_meta.json").read_text(encoding="utf-8"))
        frames = read_jsonl(rd / "frames.jsonl")
        states = read_jsonl(rd / "states.jsonl")
        assert len(frames) == len(states)
        entry = {
            "run_id": run_id,
            "scenario_id": result["scenario_id"],
            "chart": result["chart_file"],
            "chart_id": result["chart_id"],
            "chart_sha256": result["chart_sha256"],
            "totalNotes": result["totalNotes"],
            "perfect": result["perfect"],
            "great": result["great"],
            "good": result["good"],
            "miss": result["miss"],
            "score": result["score"],
            "accuracy": result["accuracy"],
            "maxCombo": result["maxCombo"],
            "rank": result["rank"],
            "pause_seconds": meta["pause_seconds"],
            "capture_format": meta["capture"]["capture_format"],
            "frame_count": len(frames),
            "max_state_frame_delta_ms": meta["capture"]["max_state_to_frame_delta_ms"],
        }
        runs.append(entry)
        for fr, st in zip(frames, states, strict=True):
            align_rows.append({
                "run_id": run_id,
                "frame_id": fr["frame_id"],
                "pts_us": fr["pts_us"],
                "t_monotonic_ms": st["t_monotonic_ms"],
                "state_frame_delta_ms": st["sample_delta_ms"],
            })
    scenarios = {
        "schema_version": "1.0.0",
        "title": "灯影节拍 · 独立中型项目游玩轨迹包",
        "order_id": 16697,
        "availability": {"sets_available_for_this_order": 1, "scenarios_per_set": 3},
        "runs": runs,
    }
    (ROOT / "dataset" / "scenarios.json").write_text(
        json.dumps(scenarios, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (ROOT / "dataset" / "alignment.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(align_rows[0]))
        writer.writeheader()
        writer.writerows(align_rows)
    print(f"wrote {len(runs)} scenario entries and {len(align_rows)} alignment rows")
    for e in runs:
        print(e["scenario_id"], e["run_id"], e["chart_id"], "frames", e["frame_count"],
              "P/G/G/M", e["perfect"], e["great"], e["good"], e["miss"],
              "max_delta_ms", e["max_state_frame_delta_ms"])


if __name__ == "__main__":
    main()
