"""Reconstruct the audit tables from the frozen run logs. No browser or network.

By default compare the tables byte for byte. --build updates only derived files.
--build also creates a portable HTML viewer using Pillow. Python 3.10+.
"""
import argparse
import base64
import csv
import hashlib
import io
import json
import sys
from bisect import bisect_left
from collections import Counter
from itertools import accumulate
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]


def table(records):
    out = io.StringIO(newline="")
    w = csv.DictWriter(out, records[0].keys(), lineterminator="\n")
    w.writeheader()
    w.writerows(records)
    return out.getvalue().encode()


def audit(root, spec):
    run = spec["run_id"]
    sid = spec["scenario_id"]
    rd = root / "dataset" / "runs" / run
    frames, states, keys, verdicts = [rows(rd / (name + ".jsonl"))
                                    for name in ("frames", "states", "inputs", "judgments")]
    meta = json.loads((rd / "capture_meta.json").read_bytes())
    require(len(frames) == len(states) == spec["frame_count"], run + " frame count")
    require(len(verdicts) == spec["totalNotes"], run + " judgments")
    counts = [s["judged"] or 0 for s in states]
    require(counts == sorted(counts) and counts[-1] == len(verdicts), run + " judged order")
    scores = list(accumulate((j["score"] for j in verdicts), initial=0))
    times = [f["t_monotonic_ms"] for f in frames]
    require(times == sorted(set(times)), run + " clock")
    origin = frames[0]["pts_us"]
    pauses = []
    for n, (f, s, count) in enumerate(zip(frames, states, counts), 1):
        require(f["frame_id"] == s["frame_id"] == n, f"{run} frame {n}")
        require(abs(f["source_timestamp_s"] * 1000 - times[n-1]) < 1e-5 and
                abs(f["source_monotonic_timestamp_s"] * 1000 - times[n-1]) < 1e-5 and
                abs(f["pts_us"] - origin - (times[n-1] - times[0])*1000) <= 1,
                f"{run} source clock {n}")
        require(abs(s["sample_delta_ms"]) <= 34 and
                abs(s["sample_delta_ms"] - s["t_monotonic_ms"] + times[n-1]) <= .00051,
                f"{run} delta {n}")
        if s["judged"] is not None:
            require(s["score"] == scores[count], f"{run} score at {n}")
        if s["paused"]:
            pauses.append(s)
    exact = {}
    key_rows = []
    for seq, q in enumerate(keys):
        t = q["t_monotonic_ms"]
        require(q["seq"] == seq and times[0] <= t <= times[-1], f"{run} key {seq}")
        require(seq == 0 or t >= keys[seq-1]["t_monotonic_ms"], f"{run} input order")
        k = bisect_left(times, t)
        lo = k-1 if times[k] != t else k
        near = min((lo, k), key=lambda a: abs(times[a] - t))
        key_rows.append(dict(run_id=run, input_seq=seq, key=q["key"], direction=q["direction"],
                             lane=q["lane"], chart_ms=q["chart_time_ms"], mono_ms=t,
                             frame_before=lo+1, frame_after=k+1, nearest_frame=near+1,
                             frame_minus_input_ms=round(times[near] - t, 3),
                             nearest_video_ms=round((frames[near]["pts_us"]-origin)/1000)))
        if q["direction"] == "down" and q["lane"] is not None:
            key = (q["lane"], q["chart_time_ms"])
            require(key not in exact, f"{run} ambiguous down {key}")
            exact[key] = q
    joined = []
    used = set()
    for seq, j in enumerate(verdicts):
        idx = bisect_left(counts, seq+1)  # ties may share the same sampled frame
        s, f = states[idx], frames[idx]
        q = exact.get((j["lane"], j["hit_chart_ms"]))
        if q:
            require(q["seq"] not in used, f"{run} duplicate down")
            used.add(q["seq"])
        status = "exact" if q else ("miss" if j["judgement"] == "MISS" else "no_keydown")
        lag = s["chart_time_ms"] - j["finalized_at_chart_ms"]
        require(0 <= lag <= 10 and j["seq"] == seq, f"{run} observed count at {seq}")
        joined.append(dict(run_id=run, judgment_seq=seq, note_id=j["note_id"], kind=j["note_type"],
                           lane=j["lane"], note_ms=j["note_time_ms"], link=status,
                           input_seq=q["seq"] if q else None, key=q["key"] if q else None,
                           input_mono_ms=q["t_monotonic_ms"] if q else None,
                           input_frame=key_rows[q["seq"]]["nearest_frame"] if q else None,
                           hit_ms=j["hit_chart_ms"], error_ms=j["error_ms"], verdict=j["judgement"],
                           awarded=j["score"], final_ms=j["finalized_at_chart_ms"], frame_id=idx+1,
                           video_ms=round((f["pts_us"]-origin)/1000), state_chart_ms=s["chart_time_ms"],
                           observed_lag_ms=lag, state_frame_ms=s["sample_delta_ms"],
                           judged=s["judged"], cumulative=s["score"], image=f["image"], sha256=f["sha256"]))
    exceptions = [(x["note_id"], x["link"]) for x in joined if x["link"] != "exact"]
    # The frozen recordings have specific gaps. A changed or new gap must fail.
    expected = {"S1": [(32, "miss"), (128, "miss")],
                "S2": [(112, "no_keydown")], "S3": [(300, "no_keydown")]}
    require(exceptions == expected[sid], f"{run} linkage changed: {exceptions}")
    require(bool(pauses) == (sid == "S2"), run + " pause")
    pause = None
    if pauses:
        p = [q for q in keys if q["key"] == "P" and q["direction"] == "down"]
        require(len(p) == 2 and len({(x["chart_time_ms"], x["score"], x["judged"])
                                     for x in pauses}) == 1, "pause drift")
        pause = dict(key_down_seq=[q["seq"] for q in p], first_frame=pauses[0]["frame_id"],
                     last_frame=pauses[-1]["frame_id"], samples=len(pauses),
                     between_inputs_ms=round(p[1]["t_monotonic_ms"]-p[0]["t_monotonic_ms"], 3),
                     chart_ms=pauses[0]["chart_time_ms"], score=pauses[0]["score"])
    info = dict(run=run, chart_sha256=spec["chart_sha256"], frames=len(frames), inputs=len(keys),
                directions=dict(Counter(q["direction"] for q in keys)),
                judgments=len(joined), links=dict(Counter(x["link"] for x in joined)),
                unpaired_lane_down_seq=[q["seq"] for q in exact.values() if q["seq"] not in used],
                max_abs_nearest_input_frame_ms=max(abs(k["frame_minus_input_ms"]) for k in key_rows),
                max_judgment_observation_lag_ms=max(x["observed_lag_ms"] for x in joined),
                distinct_result_frames=len(set(x["frame_id"] for x in joined)),
                result_screen_samples=sum(s["screen"] == "result" for s in states),
                capture_drain_ms=meta["capture_drain_ms"], first_pts_us=origin, pause=pause)
    return joined, key_rows, info


def viewer(root, joined):
    from PIL import Image
    thumbs = {}
    for x in joined:
        ref = x["sha256"]
        if ref not in thumbs:
            p = root / "dataset/runs" / x["run_id"] / x["image"]
            require(hashlib.sha256(p.read_bytes()).hexdigest() == ref, str(p))
            with Image.open(p) as im, io.BytesIO() as buf:
                im.thumbnail((480, 300), Image.Resampling.LANCZOS)
                im.save(buf, "JPEG", quality=78, optimize=True)
                thumbs[ref] = base64.b64encode(buf.getvalue()).decode("ascii")
    data = json.dumps(dict(rows=joined, images=thumbs), separators=(",", ":")).replace("<", r"\u003c")
    return (root / "tools/viewer.template.html").read_text(encoding="utf8").replace(
        "/*DATA*/null", data).encode()


def run(root=ROOT, build=False):
    notes, inputs, summary = [], [], []
    for spec in json.loads((root / "dataset/scenarios.json").read_bytes())["runs"]:
        j, k, info = audit(root, spec)
        notes.extend(j)
        inputs.extend(k)
        summary.append(info)
    products = {"dataset/note-links.csv": table(notes), "dataset/input-links.csv": table(inputs),
                "docs/trace-audit.json": (json.dumps(summary, indent=2) + "\n").encode()}
    if build:
        products["inspect.html"] = viewer(root, notes)
    for path, value in products.items():
        if build:
            (root/path).write_bytes(value)
        else:
            require((root/path).read_bytes() == value, "derived artifact differs: " + path)
    print(f"Trace audit: {len(inputs)} inputs bracketed, {len(notes)} judgments → "
          f"{dict(Counter(x['link'] for x in notes))}; all cumulative scores agree.")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true")
    try:
        run(build=parser.parse_args().build)
    except (OSError, ValueError, KeyError, IndexError) as err:
        sys.exit(f"FAIL: {err}")
