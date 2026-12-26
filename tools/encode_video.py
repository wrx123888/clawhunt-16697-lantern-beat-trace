#!/usr/bin/env python3
"""Encode native Chrome screencast JPEGs as VP8 WebM without changing their event timestamps.

Usage: python tools/encode_video.py [S1|S2 ...]
Requires Python 3.10+, PyAV/FFmpeg's VP8/libvpx encoder (``pip install av``).
"""
from pathlib import Path
import json
import shutil
import sys

from fractions import Fraction

import av
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent

def encode(run_dir):
    frame_records = [json.loads(s) for s in (run_dir / 'frames.jsonl').read_text(encoding='utf-8').splitlines() if s.strip()]
    if len(frame_records) < 2:
        raise ValueError(f'too few source frames for {run_dir.name}')
    t0 = frame_records[0]['pts_us']
    pts = [f['pts_us'] for f in frame_records]
    if any(b <= a for a, b in zip(pts, pts[1:])):
        raise ValueError('source timestamps must increase')
    out_tmp = run_dir / 'video.webm.tmp'
    with av.open(str(out_tmp), mode='w', format='webm', options={'live': '0', 'write_crc32': '0'}) as c:
        stream = c.add_stream('libvpx', rate=30, options={'deadline':'good', 'cpu-used':'4', 'crf':'29', 'b':'2M', 'g':'120', 'auto-alt-ref':'1', 'row-mt':'1'})
        stream.width = 1280
        stream.height = 800
        # WebM stores timestamps in milliseconds. Chrome's screencast PTS are
        # microseconds, so quantize to the nearest millisecond for the container.
        # The unquantized source PTS remain in frames.jsonl for audit.
        stream.time_base = Fraction(1, 1000)
        # libvpx otherwise quantizes to its default 1/30 s codec time base.
        stream.codec_context.time_base = Fraction(1, 1000)
        for ix, f in enumerate(frame_records):
            with Image.open(run_dir / f['image']) as screenshot:
                frame = av.VideoFrame.from_image(screenshot.copy())
            frame.pts = round((f['pts_us'] - t0) / 1000)
            frame.time_base = stream.time_base
            for packet in stream.encode(frame):
                c.mux(packet)
        for packet in stream.encode():
            c.mux(packet)
    out = run_dir / 'video.webm'
    out_tmp.replace(out)
    print(f'{run_dir.name}: encoded {len(frame_records)} VP8/WebM frames, {round((pts[-1] - t0)/1e6, 3)} s, {out.stat().st_size/1e6:.2f} MB')

if __name__ == '__main__':
    scenarios = json.loads((ROOT/'dataset/scenarios.json').read_text(encoding='utf-8'))['runs']
    lookup = {r['scenario_id']: r['run_id'] for r in scenarios}
    requested = sys.argv[1:]
    if not requested:
        requested = list(lookup)
    for scenario in requested:
        if scenario not in lookup:
            raise SystemExit(f'unknown scenario {scenario}; use S1 or S2')
        encode(ROOT/'dataset/runs'/lookup[scenario])
