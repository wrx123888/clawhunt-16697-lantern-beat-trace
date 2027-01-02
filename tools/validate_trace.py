#!/usr/bin/env python3
"""Validate three captured playthroughs of Lantern Beat: Lantern Town.

Needs PyAV and Pillow for video/image checks (``pip install av Pillow``).
Use ``--skip-video`` only for a metadata-only check; that mode is not the final check.

The validator checks data integrity and declared mapping, not the provenance of a consumer's
video transcode. The capture script saves Chromium's original source timestamps separately.
For a native Chrome VP8 WebM, native PTS timestamps are decoded and compared to frames.jsonl.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from collections import Counter
from fractions import Fraction
from pathlib import Path

import av
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent

def read_jsonl(p: Path):
    return [json.loads(line) for line in p.read_text(encoding='utf-8').splitlines() if line.strip()]

def read_json(p: Path):
    return json.loads(p.read_text(encoding='utf-8'))

def digest(p: Path):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def check(cond, message):
    if not cond:
        raise AssertionError(message)

REQUIRED = {
    'frames.jsonl': ('frame_id', 'pts_us', 'image', 'sha256'),
    'inputs.jsonl': ('seq', 't_monotonic_ms', 'key', 'direction', 'lane', 'target_note_id'),
    'states.jsonl': ('frame_id', 't_monotonic_ms', 'chart_time_ms', 'score', 'combo', 'accuracy', 'perfect', 'great', 'good', 'miss'),
    'judgments.jsonl': ('note_id', 'hit_chart_ms', 'error_ms', 'judgement', 'score'),
}
SCORES = {'PERFECT':1000, 'GREAT':700, 'GOOD':400, 'MISS':0}
RANKS = ((95, 'S'), (90, 'A'), (80, 'B'), (70, 'C'), (0, 'D'))

def metric_percentile(xs, p):
    if not xs:
        return 0.0
    ordered = sorted(xs)
    pos = (len(ordered) - 1) * p
    lo, hi = math.floor(pos), math.ceil(pos)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)

def round_ms(v):
    return round(v, 3)

def check_run(project: Path, entry: dict, require_capture_meta=False):
    run_id = entry['run_id']
    rd = project / 'dataset' / 'runs' / run_id
    check(rd.is_dir(), f'{run_id}: missing run dir')
    snap = project / 'snapshot' / 'game'
    chart_file = snap / entry['chart']
    check(digest(chart_file) == entry['chart_sha256'], f'{run_id}: frozen chart hash differs')
    chart = read_json(chart_file)
    notes = {n['id']:n for n in chart['notes']}
    check(len(notes) == entry['totalNotes'], f'{run_id}: declared note count differs from chart')
    result = read_json(rd / 'result.json')
    check(result['run_id'] == run_id and result['chart_sha256'] == entry['chart_sha256'], f'{run_id}: result run/chart binding differs')
    for fname, fields in REQUIRED.items():
        rows = read_jsonl(rd / fname)
        for i, row in enumerate(rows):
            check(all(k in row for k in fields), f'{run_id}/{fname}:{i + 1}: missing required field')
    frames, states, inputs, judgments = [read_jsonl(rd / n) for n in ('frames.jsonl', 'states.jsonl', 'inputs.jsonl', 'judgments.jsonl')]
    meta = read_json(rd / 'capture_meta.json')
    format_version = meta.get('capture',{}).get('capture_format')
    if format_version == 'runtime-synchronized-v2':
        check(meta.get('capture',{}).get('nominal_fps',0) == 60, f'{run_id}: capture should use original 60Hz event feed')
    check(entry.get('capture_format') == format_version, f'{run_id}: scenario format differs from original capture')
    check(len(frames) > 100 and len(states) == len(frames), f'{run_id}: frames and states must be non-empty and one-to-one')
    check([f['frame_id'] for f in frames] == list(range(1, len(frames) + 1)), f'{run_id}: frame_ids must be consecutive')
    check([f['frame_id'] for f in states] == [f['frame_id'] for f in frames], f'{run_id}: state frame_id order differs')
    check([r['seq'] for r in inputs] == list(range(len(inputs))), f'{run_id}: input records must carry their monotonic original capture seq')
    check([j['seq'] for j in judgments] == list(range(len(notes))), f'{run_id}: judgments must number 0..totalNotes-1 in engine completion order')
    # Holds finalize at their release/end deadline, so engine completion order is
    # not necessarily chart order. Require exactly one finalization per chart note.
    judged_ids = [j['note_id'] for j in judgments]
    check(len(judged_ids) == len(notes) and set(judged_ids) == set(notes),
          f'{run_id}: engine must finalize every chart note exactly once')
    check(tuple(f['pts_us'] for f in frames) == tuple(sorted(set(f['pts_us'] for f in frames))), f'{run_id}: screencast PTS must be strictly ascending')
    check(tuple(s['t_monotonic_ms'] for s in states) == tuple(sorted(set(s['t_monotonic_ms'] for s in states))), f'{run_id}: state monotonic timestamps regressed or duplicated')
    check(len({f['t_monotonic_ms'] for f in frames}) == len(frames), f'{run_id}: ambiguous duplicate capture timestamp')
    max_transition = max(abs(s['sample_delta_ms']) for s in states)
    check(max_transition <= 34, f'{run_id}: source timestamp and synchronized state differ by {max_transition} ms')
    check(meta['run_id'] == run_id and not meta['problems'], f'{run_id}: capture console/runtime problems recorded')
    check(meta['chart_sha256'] == entry['chart_sha256'], f'{run_id}: capture meta chart binding differs')
    check(meta['capture']['frame_count'] == len(frames), f'{run_id}: capture meta frame_count differs')
    check(meta['ui_selection']['gameChartId'] == chart['id'] and meta['ui_selection']['autoPlay'] is False, f'{run_id}: selection not autoplay/off or wrong chart')
    check(result['scripted_play'] is True and result['chart_file'] == entry['chart'], f'{run_id}: scenario/script disclosure binding differs')
    check(any(e.get('type') == 'chart_select_button' for e in meta['events']) and any(e.get('trigger') == 'songList click' for e in meta['events']), f'{run_id}: missing real song-list selection event')
    # Both anchor operands are float milliseconds; the stored microsecond anchor
    # is rounded to the nearest microsecond, so sub-microsecond remainder is expected.
    check(abs((meta['time_origin_epoch_ms'] + meta['t0_monotonic_ms']) * 1000 - meta['t0_epoch_us']) < 1, f'{run_id}: anchor epoch differs from monotonic origin')
    # Check image bytes versus original log, not just image names.
    for f in frames:
        im = rd / f['image']
        check(im.is_file() and digest(im) == f['sha256'], f"{run_id}/{f['image']}: snapshot image hash mismatch")
    expected_images = {Path(f['image']).name for f in frames}
    actual_images = {p.name for p in (rd / 'frames').glob('*.jpg')}
    check(actual_images == expected_images,
          f'{run_id}: frames directory differs from frames.jsonl ({len(actual_images)} files vs {len(expected_images)} rows)')
    # Scores come from the game's exact scoring/rank logic. Every completion is checked.
    counts = Counter(j['judgement'] for j in judgments)
    check(set(counts) <= set(SCORES), f'{run_id}: unknown judgment accepted')
    for j in judgments:
        n = notes[j['note_id']]
        check(j['lane'] == n['lane'] and j['note_time_ms'] == n['timeMs'] and j['note_type'] == n['type'], f"{run_id}: judgment {j['note_id']} wrong chart binding")
        check(j['score'] == SCORES[j['judgement']], f"{run_id}: judgment {j['note_id']} score rule")
        check(j['hit_chart_ms'] is None if j['error_ms'] is None else j['hit_chart_ms'] == n['timeMs'] + j['error_ms'], f"{run_id}: judgment {j['note_id']} hit time mismatch")
        delta = j['error_ms']
        if delta is None:
            check(j['judgement'] == 'MISS' and j['reason'] in ('miss', 'early-release'), f"{run_id}: missing error requires the engine timeout/early-release reason")
        else:
            expected = 'PERFECT' if abs(delta) <= 45 else 'GREAT' if abs(delta) <= 90 else 'GOOD' if abs(delta) <= 135 else None
            check(j['judgement'] == expected, f"{run_id}: judgment {j['note_id']} is outside the actual hit window")
            check(j['reason'] in ('press','hold-release','hold-complete'), f"{run_id}: off-note result lacks play reason")
    score = sum(j['score'] for j in judgments)
    # One counter per note finalization. The combo starts at zero, resets on MISS.
    best = combo = 0
    for j in judgments:
        combo = 0 if j['judgement'] == 'MISS' else combo + 1
        best = max(best, combo)
    acc = round(score / (len(notes) * 1000) * 10000) / 100
    check(result['completed'] is True, f'{run_id}: game did not complete')
    check(result['totalNotes'] == len(judgments) and result['judged'] == len(judgments), f'{run_id}: judged/total mismatch')
    for k in ('perfect','great','good','miss'):
        check(result[k] == counts[k.upper()], f'{run_id}: result {k} differs from engine history')
        check(entry[k] == result[k], f'{run_id}: scenarios {k} differs from result')
    check(result['score'] == entry['score'] == score, f'{run_id}: score mismatch')
    check(result['accuracy'] == entry['accuracy'] == acc, f'{run_id}: accuracy mismatch')
    check(result['maxCombo'] == entry['maxCombo'] == best, f'{run_id}: combo mismatch')
    check(result['rank'] == entry['rank'] == next(r for cut, r in RANKS if acc >= cut), f'{run_id}: rank mismatch')
    check(result['fullCombo'] == (counts['MISS'] == 0) and result['allPerfect'] == (counts['PERFECT'] == len(notes)), f'{run_id}: badge mismatch')
    # Check how far engine's last stated HUD is from result and that all runtime features appear.
    final = states[-1]
    check(final['screen'] == 'result' and final['judged'] == len(notes), f'{run_id}: final visible state must be the result screen with complete judgments')
    # The result screen does not display a live current-combo field; it displays
    # max combo. The observer deliberately records combo=null off the play screen.
    check((final['score'],final['accuracy'],final['perfect'],final['great'],final['good'],final['miss']) == (score,acc,counts['PERFECT'],counts['GREAT'],counts['GOOD'],counts['MISS']), f'{run_id}: final state HUD is not final result')
    check(final.get('max_combo') == best, f'{run_id}: final state max combo is not final result')
    check(final['combo'] in (None, combo), f'{run_id}: final state combo is inconsistent')
    check(any(s['score'] is not None for s in states) and any(s['score'] is None for s in states), f'{run_id}: missing menu/loading-to-play HUD evolution')
    phase, times = None, []
    for s in states:
        now_phase = 'paused' if s['paused'] else 'result' if s['screen'] == 'result' else s['screen']
        if now_phase != phase:
            times.append((now_phase, s['t_monotonic_ms']))
            phase = now_phase
    check('play' in dict(times), f'{run_id}: no actual playing state')
    if entry['pause_seconds']:
        check('paused' in dict(times), f'{run_id}: missing pause state')
        p_idx = next(i for i, (ph, t) in enumerate(times) if ph == 'paused')
        pause_seconds = times[p_idx + 1][1] - times[p_idx - 1][1] if 0 < p_idx < len(times) - 1 else 0
        check(times[p_idx - 1][0] == 'play' and times[p_idx + 1][0] == 'play', f'{run_id}: did not genuinely pause and resume play')
        check(pause_seconds >= 1.8, f'{run_id}: no sustained real pause ({pause_seconds:.3f}s)')
        check(len({s['chart_time_ms'] for s in states if s['paused']}) <= 4, f'{run_id}: chart regressed while paused')
    else:
        check('paused' not in dict(times), f'{run_id}: pause in a non-pausing scenario')
    # Map all engine history finalizations onto the captured display timeline.
    before, after, near_finalize = 0, 0, []
    for j in judgments:
        finish = j['finalized_at_chart_ms']
        nearby = [s for s in states if s['screen'] == 'play' and not s['paused'] and s['chart_time_ms'] is not None and abs(s['chart_time_ms'] - finish) <= 34]
        if not nearby:
            before += 1
        else:
            near_finalize.append(len(nearby))
            after += len(nearby)
    # Key events are observed input delivery records. A key that was already down may be
    # intentionally ignored by the engine, so every legal physical down/up is still logged.
    result_screen_at = next(s['t_monotonic_ms'] for s in states if s['screen'] == 'result')
    # The recorder explicitly releases all four lane keys after the result is reached;
    # those harmless cleanup keyups are part of the audit log but are not judgments.
    game_inputs = [q for q in inputs if q['t_monotonic_ms'] < result_screen_at]
    by_key = {}
    for key in {r['key'] for r in game_inputs}:
        ds = [dr['direction'] for dr in game_inputs if dr['key'] == key]
        if key == 'P':
            check(len(ds) >= 2 and len(ds) % 2 == 0, f'{run_id}: unmatched pause key transitions')
        else:
            check(ds.count('down') == ds.count('up') and ds[0] == 'down' and all(a != b for a, b in zip(ds, ds[1:])), f"{run_id}: unmatched key transition for {key}")
    for q in inputs:
        if q['lane'] is None:
            continue
        if q['direction'] == 'down':
            target = q['target_note_id']
            if target is not None:
                check(target in notes, f'{run_id}: invalid input target note')
                check(notes[target]['lane'] == q['lane'], f'{run_id}: wrong lane for target')
                n = notes[target]
                hr = [j for j in judgments if j['note_id'] == target][0]
                check(q['hold_grade'] == hr['judgement'] and q['delta_ms'] == hr['error_ms'], f'{run_id}: input grade and engine grade disagree at note {target}')
            by_key.setdefault(q['lane'], []).append(q)
    if entry['pause_seconds']:
        check(any(q['key'] == 'P' for q in inputs), f'{run_id}: no P keyboard event in input file')
    if entry['scenario_id'] == 'S1':
        check(counts['MISS'] >= 1 and counts['PERFECT'] < len(notes), f'{run_id}: expected deliberate non-PERFECT gameplay including a MISS')
    if entry['scenario_id'] == 'S2':
        check(any(q['key'] == 'P' for q in inputs), f'{run_id}: no P keyboard event in input file')
    # Decode the deliverable video, including its container timestamps, whenever PyAV is installed.
    video = {}
    path = rd / 'video.webm'
    check(path.is_file() and path.stat().st_size > 0, f'{run_id}: missing video.webm')
    if not require_capture_meta:
        with av.open(str(path), mode='r') as container:
            streams = [s for s in container.streams if s.type == 'video']
            check(len(streams) == 1, f'{run_id}: expected a single video stream')
            stream = streams[0]
            check(stream.codec_context.name == 'vp8', f'{run_id}: expected VP8')
            check((stream.width,stream.height) == (1280,800), f'{run_id}: expected 1280x800')
            check(not any(x.type == 'audio' for x in container.streams), f'{run_id}: unexpected audio; this bundle is video-only')
            offsets = []
            decoded = 0
            frame = None
            # WebM/VP8 container times are zero-based: encode_video.py subtracts the
            # first frame's screencast-anchored pts_us from every frame. Compare the
            # decoded timestamps to that same offset form (the constant shift is
            # reported in the per-run summary, so it is not hidden).
            video_origin_us = frames[0]['pts_us']
            for frame in container.decode(video=0):
                decoded += 1
                pts_us = round(float(frame.pts * frame.time_base) * 1_000_000)
                expected_us = frames[decoded - 1]['pts_us'] - video_origin_us
                # WebM stores milliseconds, so a source microsecond PTS is
                # quantized to the nearest millisecond (at most 500 us error).
                # Exact source timestamps stay unchanged in frames.jsonl.
                check(abs(pts_us - expected_us) <= 500, f'{run_id}: video PTS differs by more than 0.5 ms at index {decoded - 1}: {pts_us} != {expected_us}')
                offsets.append(abs(pts_us - expected_us))
            check(decoded == len(frames), f'{run_id}: decoded frame count {decoded} differs from frames {len(frames)}')
            video = {'stream':'vp8', 'size':f'{stream.width}x{stream.height}', 'audio_tracks':0, 'decoded_frames':decoded, 'container_pts_mismatches':sum(x > 500 for x in offsets), 'max_abs_pts_error_us':max(offsets, default=0), 'video_sha256':digest(path), 'container_pts_origin_us':0, 'screencast_pts_origin_us':video_origin_us}
    # Frame cadence, distribution and raw cross-stream alignment.
    pts_ms = [f['pts_us']/1000 for f in frames]
    gaps = [b - a for a, b in zip(pts_ms, pts_ms[1:])]
    nominal_fps = meta['capture']['nominal_fps']
    nominal_gap = 1000/nominal_fps
    dup = sum(g <= 1 for g in gaps)
    dropped = sum(max(0, round(g/nominal_gap) - 1) for g in gaps if g > 1.5 * nominal_gap)
    long_gaps = [(i+1, round(g,3)) for i, g in enumerate(gaps) if g > 1.5*nominal_gap]
    # A state timestamp is merged onto the nearest received event, not a uniformly spaced target grid.
    frame_t = [f['t_monotonic_ms'] for f in frames]
    even_alignment = sum(s['t_monotonic_ms'] >= frame_t[0] - 1 and s['t_monotonic_ms'] <= frame_t[-1] + 1 for s in states)
    check(even_alignment > 0.99*len(states), f'{run_id}: captured frames fail to cover the live timeline')
    # Judgment records carry chart time (not a separate monotonic timestamp).
    # Any judgment that predates the captured live timeline was already counted
    # as having no nearby visible play-state instance above.
    before_first = before
    check(before_first == 0, f'{run_id}: engine judgment completed before captured control state')
    errors = [abs(s['sample_delta_ms']) for s in states]
    return {
        'run_id': run_id, 'scenario_id': entry['scenario_id'], 'chart_id': chart['id'], 'chart': chart_file.relative_to(project).as_posix(),
        'chart_sha256': entry['chart_sha256'], 'chart_notes_verified': len(notes),
        'perfect': counts['PERFECT'], 'great':counts['GREAT'], 'good':counts['GOOD'], 'miss':counts['MISS'],
        'score':score, 'accuracy':acc,'maxCombo':best,'rank':result['rank'],'fullCombo':result['fullCombo'],'allPerfect':result['allPerfect'],
        'frames':len(frames),'recorded_duration_ms':round_ms(pts_ms[-1] - pts_ms[0]), 'actual_average_fps':round((len(frames)-1)*1000/(pts_ms[-1]-pts_ms[0]),3),
        'nominal_event_fps':nominal_fps,'normal_nominal_ms_count':sum(abs(g-nominal_gap)<0.5 for g in gaps),'duplicate_timestamps_or_under_1ms':dup,'estimated_dropped_source_frames':dropped,'source_gaps_over_50ms':long_gaps, 'capture_receive_span_over_state_span_pct': round((pts_ms[-1]-pts_ms[0]) / (states[-1]['t_monotonic_ms'] - states[0]['t_monotonic_ms']) * 100,2),
        'max_state_frame_delta_ms':max_transition, 'median_state_frame_delta_ms':round_ms(metric_percentile(errors,0.50)), 'p99_state_frame_delta_ms':round_ms(metric_percentile(errors,0.99)),
        'judgment_total':len(judgments), 'all_judgments_hit_window_and_score_verified':True, 'all_input_target_grades_verified':True,
        'unmatched_judgment_to_visible_play_state':before, 'judgments_before_first_frame':before_first, 'matched_judgment_nearby_state_instances':after,'min_nearby_state_instances_per_judgment':min(near_finalize,default=0),
        'unmatched_input_with_non_null_target':sum(q['direction']=='down' and q['lane'] is not None and q['target_note_id'] is not None and not any(s['screen'] == 'play' and s['t_monotonic_ms'] >= q['t_monotonic_ms'] - 34 and s['t_monotonic_ms'] <= q['t_monotonic_ms'] + 34 for s in states) for q in inputs),
        'input_records':len(inputs),'input_down_records':sum(q['direction']=='down' for q in inputs),'input_up_records':sum(q['direction']=='up' for q in inputs),
        'input_down_with_unbound_target':sum(q['direction']=='down' and q['lane'] is not None and q['target_note_id'] is None for q in inputs),
        'frames_sha256':digest(rd/'frames.jsonl'),'inputs_sha256':digest(rd/'inputs.jsonl'),'judgments_sha256':digest(rd/'judgments.jsonl'),'states_sha256':digest(rd/'states.jsonl'),'result_sha256':digest(rd/'result.json'),'video':video,
        'phase_timeline':[{'phase': ph, 'ms_from_capture_start':round_ms(t - states[0]['t_monotonic_ms'])} for ph,t in times],
    }

def dump_log(results, requested_log):
    if requested_log:
        p = Path(requested_log).resolve()
        # Allow only a file inside this deliverable, excluding dataset run contents.
        check(ROOT in p.parents and 'runs' not in p.relative_to(ROOT).parts, 'log output should be inside the deliverable root, not in a run directory')
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({'runs':results}, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', type=Path, default=ROOT)
    ap.add_argument('--skip-video', action='store_true', help='Metadata-only check; explicitly not full video validation.')
    ap.add_argument('--write-log', type=Path, help='Write machine-readable validation summary inside this bundle.')
    args = ap.parse_args()
    project = args.root.resolve()
    print('Lantern Beat trace validator', flush=True)
    # No root-relative checksum is trusted until independent artifact integrity has run.
    manifest = project / 'MANIFEST.sha256'
    check(manifest.is_file(), 'MANIFEST missing')
    if manifest.exists():
        listed = set()
        count = 0
        for raw in manifest.read_text(encoding='utf-8').splitlines():
            if not raw.strip():
                continue
            sig, rel = raw.split('  ', 1)
            check(rel not in listed and rel != 'MANIFEST.sha256', 'Duplicate/self manifest entry')
            listed.add(rel)
            p = project / rel
            check(p.is_file() and p.resolve().is_relative_to(project), f'MANIFEST: missing or invalid path {rel}')
            check(digest(p) == sig, f'MANIFEST: checksum differs for {rel}')
            count += 1
        actual = {p.relative_to(project).as_posix() for p in project.rglob('*')
                  if p.is_file() and p != manifest and
                  not {'.git', '__pycache__'}.intersection(p.relative_to(project).parts)}
        check(actual == listed, 'MANIFEST coverage differs: ' + str(sorted(actual ^ listed)[:4]))
        print(f'MANIFEST: {count}/{count} recorded files match')
    scenarios = read_json(project / 'dataset' / 'scenarios.json')
    entries = scenarios['runs']
    check(len(entries) == 3 and len({e['run_id'] for e in entries}) == 3, 'expected exactly three distinctly named runs')
    check({e['scenario_id'] for e in entries} == {'S1','S2','S3'}, 'expected exactly S1/S2/S3')
    check(scenarios['availability'] == {'sets_available_for_this_order':1, 'scenarios_per_set':3}, 'must not invent inventory')
    results = [check_run(project, e, bool(args.skip_video)) for e in entries]
    from inspect_trace import run as inspect_run
    inspect_run(project)
    if args.skip_video:
        check(all(e.get('capture_format') == 'runtime-synchronized-v2' for e in entries), 'capture format not yet finalized')
    if not args.skip_video:
        # Independently decode one representative JPEG and check the alignment summary rows.
        align = list(csv.DictReader((project/'dataset'/'alignment.csv').open(encoding='utf-8', newline='')))
        check(len(align) == sum(r['frames'] for r in results), 'CSV alignment count differs')
        for r in results:
            rr = [row for row in align if row['run_id'] == r['run_id']]
            for srcfile, key in [('frames.jsonl','frames_sha256'),('states.jsonl','states_sha256'),('inputs.jsonl','inputs_sha256'),('judgments.jsonl','judgments_sha256')]:
                ff = read_jsonl(project/'dataset'/'runs'/r['run_id']/srcfile)
                check(len(rr) == r['frames'] and rr[0]['run_id']==r['run_id'], 'CSV missing/incorrect row for run')
                if srcfile == 'states.jsonl':
                    check(all(float(a['t_monotonic_ms']) == s['t_monotonic_ms'] and
                              float(a['state_frame_delta_ms']) == s['sample_delta_ms']
                              for a, s in zip(rr, ff, strict=True)), 'CSV state clock or signed delta differs')
                if srcfile in ('frames.jsonl', 'states.jsonl'):
                    check([x['frame_id'] for x in ff] == list(range(1, r['frames']+1)), f'CSV/Trace {srcfile} frame sequence differs')
                else:
                    check([x['seq'] for x in ff] == list(range(len(ff))), f'{srcfile}: record sequence differs')
            check([int(row['frame_id']) for row in rr] == list(range(1, r['frames']+1)), 'CSV frame sequence not complete')
            csv_err = [abs(float(row['state_frame_delta_ms'])) for row in rr]
            check(round(max(csv_err),3) == r['max_state_frame_delta_ms'], 'CSV max alignment discrepancy differs from calculation')
            for line, row in zip(read_jsonl(project/'dataset'/'runs'/r['run_id']/'frames.jsonl'), rr, strict=True):
                check(int(row['pts_us'])==line['pts_us'], 'CSV PTS differs from original frame log')
            check(r['video']['decoded_frames'] == r['frames'] and r['video']['container_pts_mismatches']==0 and 0 <= r['video']['max_abs_pts_error_us']<=500, f"{r['run_id']}: video timestamp verification failed")
            check(r['unmatched_judgment_to_visible_play_state']==0 and r['unmatched_input_with_non_null_target']==0, f"{r['run_id']}: unmatched non-null input or judgment")
            rd = project/'dataset'/'runs'/r['run_id']
            # Check JPEG decoding and the geometry without making claims about encoded-frame content beyond the sample.
            idx = r['frames']//2 + 1
            fmeta = read_jsonl(rd/'frames.jsonl')[idx - 1]
            with Image.open(rd/fmeta['image']) as im:
                check(im.size == (1280,800) and im.format == 'JPEG', f"{r['run_id']}: JPEG size or format mismatch")
                im.verify()
    print('PASS: 3/3 complete runs; finish verified against actual scores, scores and hit windows; preserved source clocks and images')
    for r in results:
        print(f"[{r['scenario_id']}] {r['run_id']} {r['chart_id']} | {r['frames']} frames; timestamp cadence checks / {r['recorded_duration_ms']}ms / {r['actual_average_fps']} fps | state-to-frame max {r['max_state_frame_delta_ms']}ms < 34ms | P/G/G/M {r['perfect']}/{r['great']}/{r['good']}/{r['miss']} | {r['score']} {r['accuracy']}% {r['rank']}")
        print('    ESTIMATED dropped capture frames:', r['estimated_dropped_source_frames'], 'source gaps >50ms:', r['source_gaps_over_50ms'])
        print('    frame checksums, schema values, final count, score/accuracy/combo, hit windows and PTS:', r['video'] or 'video not checked in this mode')
    if args.skip_video:
        print('DATA/METADATA CHECK ONLY: video decoding not checked. Do not report this mode as complete final validation.')
    resolved = sorted(project.rglob('*'))
    violations = [p.as_posix() for p in resolved if p.is_file() and '.git' not in p.relative_to(project).parts and (p.name in {'.env','quickstart_response.json','login_attempt.json'} or '.trace-profile' in p.parts or p.suffix in {'.log','.pem'} and p.name!='validation.log')]
    check(not violations, 'unexpected auxiliary/log/secret files in deliverable tree: ' + ', '.join(violations))
    dump_log(results, args.write_log)
    return 0

if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (AssertionError, ValueError, OSError, KeyError) as exc:
        print('FAIL:', exc, file=sys.stderr)
        raise SystemExit(1)
