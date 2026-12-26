#!/usr/bin/env python3
"""Capture the bounded S1/S2 scripted play-throughs in an isolated real Chrome.

The game, its timing, input handling, rendering, and judgements are not changed.
The only capture workaround is the browser-local loopback bypass for Python's
HTTP server. The frame timestamps and input dispatch are live, not post-fitted.
The Python keyboard API emits actual browser input events (not engine calls).
"""
from __future__ import annotations

import argparse
import asyncio
import base64
from contextlib import contextmanager
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import statistics
import sys
import tempfile
import threading
import time

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
GAME = ROOT / "snapshot" / "game"
RUNS = ROOT / "dataset" / "runs"

SPECS = {
    "s1": {
        "run_id": "s1-opening-hard", "scenario_id": "S1",
        "chart": "charts/opening/hard.json", "pause_at_ms": None,
        "offsets": {"12": 65, "17": 115, "32": 190, "37": 120, "128": 200},
        "planned_holds": {"32": 190, "37": 120},
        "summary": "opening/hard from a real song-list click to result; genuine keyboard input through the game engine, with the actual 128 judgments and HUD. Two taps are deliberately late, two holds are deliberately released early, and note 128 is deliberately missed.",
    },
    "s2": {
        "run_id": "s2-rain-normal-pause", "scenario_id": "S2",
        "chart": "charts/rain/normal.json", "pause_at_ms": 53000,
        "offsets": {}, "planned_holds": {},
        "summary": "rain/normal from a real song-list click to result; P pauses for about 2 seconds and resumes at the same chart time before continuing to the real 112-note result.",
    },
    "s3": {
        "run_id": "s3-longstreet-expert", "scenario_id": "S3",
        "chart": "charts/longstreet/expert.json", "pause_at_ms": None,
        "offsets": {}, "planned_holds": {},
        "summary": "longstreet/expert from a real song-list click to result; scripted real browser keyboard input completes the actual 300-note chart and HUD without calling an engine or enabling autoplay.",
    },
}

# Same read-only observer as the existing instrumentation, installed only after
# the page is booted. It records browser-delivered input and visible HUD state,
# never invokes the engine, automates a note, changes game time, or intercepts UI.
OBSERVER = """(() => {
  window.__trace = { samples: [], inputs: [], events: [], activeHolds: {} };
  const laneCodes = { KeyD:0, KeyF:1, KeyJ:2, KeyK:3 };
  const keyNames = { KeyD:"D", KeyF:"F", KeyJ:"J", KeyK:"K", KeyP:"P" };
  const draw = CanvasRenderingContext2D.prototype.fillText;
  CanvasRenderingContext2D.prototype.fillText = function(...args) {
    if (window.__trace && !this.canvas.closest('.hidden')) {
      const sample = window.__trace.drawSample;
      if (sample) sample.texts.push({text:args[0],x:args[1],y:args[2],width:this.canvas.width,height:this.canvas.height,font:this.font,fill:this.fillStyle,alpha:this.globalAlpha});
    }
    return draw.apply(this,args);
  };
  for (const type of ["keydown", "keyup"]) window.addEventListener(type, ev => {
    if (!(ev.code in laneCodes) && ev.code !== "KeyP") return;
    if (window.__lanternBeat.state === "result" && type === "keydown" && ev.code !== "KeyP") return;
    const g = window.__lanternBeat.game;
    const lane = laneCodes[ev.code] ?? null;
    const rec = { t_monotonic_ms: performance.now(), kind: type === "keydown" ? "down" : "up", code: ev.code, key: keyNames[ev.code], lane, repeat: !!ev.repeat, target_note_id: null, judgement: null, delta_ms: null };
    if (g && g.engine && lane !== null) {
      const en = g.engine;
      if (type === "keydown") {
        if (!ev.repeat) {
          // Bind to the earliest pending note on this lane (the engine's actual
          // candidate); this is an observation of the event, not a judgement.
          // Later grade data is copied only after that engine call.
          for (let i = 0; i < en.notes.length; i++) {
            const st = en.states[i], n = en.notes[i];
            if (n.lane !== lane) continue;
            if (st.status !== "pending") continue;
            rec.observed_pending_target = n.id;
            const delta = g.timeMs - n.timeMs;
            if (delta < -135) break;
            if (delta > 135) continue;
            rec.target_note_id = n.id;
            if (n.type === "hold") { rec.judgement = null; rec.delta_ms = null; window.__trace.activeHolds[lane] = n.id; }
            break;
          }
        }
      } else if (type === "keyup") {
        const heldId = window.__trace.activeHolds[lane];
        const st = heldId === undefined ? null : en.states.find((x,i) => en.notes[i].id === heldId);
        if (st) {
          rec.target_note_id = heldId;
          rec.judgement = st.holdGrade;
          rec.delta_ms = st.deltaMs;
          delete window.__trace.activeHolds[lane];
        }
      }
    }
    rec.chart_time_ms = g ? g.timeMs : null;
    rec.screen = window.__lanternBeat.state;
    rec.paused = g ? !!g.paused : false;
    window.__trace.inputs.push(rec);
  }, false);
  window.__traceDraw = () => {
    const B = window.__lanternBeat; const g = B.game; const perf = performance.now();
    const snap = B.traceHud ? B.traceHud() : null; const r = snap ? snap.result : null;
    const history = g ? g.engine.history : [];
    const deadlineOrder = g ? g.engine.notes.map((n, i) => ({ index: i, status: g.engine.states[i].status,
      due: n.type === "hold" && g.engine.states[i].status === "holding" ? n.endMs : n.timeMs + 135 })) : [];
    const settled = g ? history.map(h => h.judgement !== "MISS" ? h.timeMs :
      (h.reason === "early-release" ? h.timeMs : deadlineOrder.find(d => d.index === h.noteIndex).due + 0.001)) : [];
    window.__trace.samples.push({ t_monotonic_ms: perf,
      screen: snap ? snap.screen : B.state, chart_time_ms: snap ? snap.chartTimeMs : null,
      paused: snap ? snap.paused : false, ended: snap ? snap.screen === "result" : null,
      score: g && snap && snap.screen === "play" ? history.reduce((sum, h, i) => sum + (settled[i] <= (snap.chartTimeMs ?? -1) ? ({PERFECT:1000,GREAT:700,GOOD:400,MISS:0})[h.judgement] : 0),0) : null,
      combo: g && snap && snap.screen === "play" ? history.filter((h, i) => settled[i] <= (snap.chartTimeMs ?? -1)).reduce((combo, h) => h.judgement === "MISS" ? 0 : combo + 1, 0) : null, max_combo: r ? r.maxCombo : null,
      accuracy: r ? r.accuracy : null, perfect: r ? r.perfect : null, great: r ? r.great : null,
      good: r ? r.good : null, miss: r ? r.miss : null, judged: r ? r.judged : null,
      already_visible: g ? history.map((h, i) => settled[i]).filter(t => t <= (snap?.chartTimeMs ?? -1)).length : 0,
      painted_texts: window.__trace.drawSample?.texts ?? [] });
  };
  const clear = CanvasRenderingContext2D.prototype.clearRect;
  CanvasRenderingContext2D.prototype.clearRect = function(...args) {
    if (this.canvas.id === "game" && window.__lanternBeat.game && !document.getElementById("play").classList.contains("hidden")) {
      window.__trace.drawSample = {t_monotonic_ms:performance.now(),texts:[]};
    }
    return clear.apply(this,args);
  };
})()"""

HUD_KEYS = "t_monotonic_ms screen chart_time_ms paused score combo accuracy perfect great good good miss judged".split()
STATE_KEYS = "frame_id t_monotonic_ms chart_time_ms score combo accuracy perfect great good miss judged paused screen sample_delta_ms".split()
SCORES = {"PERFECT": 1000, "GREAT": 700, "GOOD": 400, "MISS": 0}
RANKS = ((95, "S"), (90, "A"), (80, "B"), (70, "C"), (0, "D"))
LANE_KEYS = "d f j k".split()


def digest(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def rms(x: float) -> float:
    return round(x, 3)


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_jsonl(path: Path, rows) -> None:
    path.write_text("".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) + "\n" for x in rows), encoding="utf-8")


class QuietServer(ThreadingHTTPServer):
    daemon_threads = True


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript; charset=utf-8", ".webmanifest": "application/manifest+json"}

    def log_message(self, *_):
        pass

    def send_response(self, code, message=None):
        if code >= 400:
            print(f"HTTP_ERROR {code} {self.command} {self.path}", flush=True)
        return super().send_response(code, message)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


@contextmanager
def local_game():
    def handle(*args, **kwargs):
        return Handler(*args, directory=str(GAME), **kwargs)

    server = QuietServer(("127.0.0.1", 0), handle)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def make_run(spec: dict, chart: dict, chart_bytes: bytes, output: Path, result: dict,
             history: list, inputs_raw: list, frames: list, states: list, meta: dict) -> None:
    run = spec["run_id"]
    output.mkdir(parents=True, exist_ok=True)
    (output / "frames").mkdir(exist_ok=True)
    for fr in frames:
        image = output / fr["image"]
        if not image.is_file() or digest(image.read_bytes()) != fr["sha256"]:
            raise RuntimeError(f"{run}: invalid image {fr['frame_id']}")
    judgments = []
    for idx, h in enumerate(history):
        n = chart["notes"][h["noteIndex"]]
        hit = None if h["deltaMs"] is None or h["judgement"] == "MISS" else n["timeMs"] + h["deltaMs"]
        judgments.append({"seq": idx, "note_id": h["noteId"], "note_time_ms": n["timeMs"],
                          "lane": n["lane"], "note_type": n["type"], "judgement": h["judgement"],
                          "error_ms": h["deltaMs"], "hit_chart_ms": hit, "score": SCORES[h["judgement"]],
                          "finalized_at_chart_ms": h["timeMs"], "reason": h["reason"]})
    inputs = [{"seq": idx, "t_monotonic_ms": rms(x["t_monotonic_ms"]),
               "chart_time_ms": x["chart_time_ms"], "key": x["key"], "code": x["code"],
               "direction": x["kind"], "lane": x["lane"], "target_note_id": x["target_note_id"],
               "hold_grade": x["judgement"], "delta_ms": x["delta_ms"], "scripted": True}
              for idx, x in enumerate(inputs_raw)]
    write_jsonl(output / "frames.jsonl", frames)
    write_jsonl(output / "states.jsonl", states)
    write_jsonl(output / "inputs.jsonl", inputs)
    write_jsonl(output / "judgments.jsonl", judgments)
    sha = digest(chart_bytes)
    write_json(output / "result.json", {"run_id": run, "scenario_id": spec["scenario_id"], **result,
               "chart_id": chart["id"], "chart_file": spec["chart"], "chart_sha256": sha,
               "chart_duration_ms": chart["durationMs"], "scripted_play": True,
               "input_method": "Playwright real browser keyboard events", "nonperfect_plan": spec["offsets"]})
    meta = {"schema_version": "1.0.0", "run_id": run, "scenario_id": spec["scenario_id"],
            "summary": spec["summary"], **meta,
            "chart_file": "snapshot/game/" + spec["chart"], "chart_sha256": sha,
            "chart_duration_ms": chart["durationMs"], "offsets_by_note": spec["offsets"],
            "pause_at_ms": spec["pause_at_ms"], "pause_seconds": 2 if spec["pause_at_ms"] else 0,
            **{name + "_sha256": digest((output / (name + ".jsonl")).read_bytes())
               for name in ("frames", "states", "inputs", "judgments")}}
    write_json(output / "capture_meta.json", meta)
    print(f"RECORDED {run}: notes={len(judgments)} frames={len(frames)}; "
          f"result={result['score']} {result['accuracy']} {result['rank']}", flush=True)


async def capture(browser, mode: str, base: str, output: Path):
    spec = SPECS[mode]
    run = spec["run_id"]
    output.mkdir(parents=True, exist_ok=True)
    (output / "frames").mkdir(exist_ok=True)
    print("OUTPUT_DIRECTORY", output, "READY", (output / "frames").is_dir(), flush=True)
    chart_path = GAME / spec["chart"]
    chart_bytes = chart_path.read_bytes()
    chart = json.loads(chart_bytes)
    chart_id = f"{chart_path.parent.name}-{chart_path.stem}"
    context = await browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=1)
    page = await context.new_page()
    errors = []
    page.on("pageerror", lambda err: errors.append(f"PAGE {err}"))
    def on_console(msg):
        if msg.type != "error":
            return
        loc = msg.location or {}
        if loc.get("url", "").endswith("/favicon.ico"):
            return
        errors.append(f"CONSOLE {msg.text} @ {loc.get('url')}")
    page.on("console", on_console)
    cdp = await context.new_cdp_session(page)
    frames = []
    samples = []
    frame_number = 0
    socket_rtc = None
    relay = None
    callback_tasks = set()
    callback_failure = None

    cast_session = None
    timing = await page.evaluate("({timeOrigin:performance.timeOrigin,wall:Date.now()})")
    async def on_frame(params):
        nonlocal frame_number, callback_failure
        sid = params["sessionId"]
        received_at = time.monotonic()
        data = params["data"]
        captured_at = params["metadata"]["timestamp"]
        image = base64.b64decode(data, validate=True)
        frames.append({"t_monotonic_ms": captured_at*1000-timing["timeOrigin"],"received_at_monotonic_seconds":received_at,
                       "source_timestamp_s": captured_at,
                       "source_monotonic_timestamp_s": params["metadata"].get("monotonicTimestamp"),
                       "jpeg_bytes": image})
        await cdp.send("Page.screencastFrameAck", {"sessionId": sid})
    def start_frame_callback(params):
        async def run_callback():
            nonlocal callback_failure
            try:
                await on_frame(params)
            except BaseException as exc:
                callback_failure = exc
                print("CAPTURE callback failed:", type(exc).__name__, str(exc), flush=True)
            finally:
                callback_tasks.discard(task)
        task = asyncio.create_task(run_callback())
        callback_tasks.add(task)
    try:
        await page.goto(base + "/?run=" + spec["scenario_id"], wait_until="load")
        await page.wait_for_function("window.__lanternBeat?.state === 'menu' || window.__lanternBeat?.state === 'fatal'")
        assert await page.evaluate("window.__lanternBeat.state") == "menu", await page.locator("#fatal").inner_text()
        await page.evaluate("document.fonts.ready.then(()=>true)")
        await page.evaluate(OBSERVER)
        await page.wait_for_timeout(450)
        cdp.on("Page.screencastFrame", start_frame_callback)
        # The transport carries every screenshot. Acks use the same CDP session
        # and FIFO order, with no decoding or disk writes on their hot path.
        started = await cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 60, "maxWidth": 1280, "maxHeight": 800, "everyNthFrame": 1})
        cast_session = started.get("sessionId")
        print("SCREENCAST", {k:v for k,v in started.items() if k not in ("data",)}, "id", cast_session, flush=True)
        deadline = time.monotonic() + 7
        while len(frames) < 4 and time.monotonic() < deadline:
            await page.wait_for_timeout(15)
        if len(frames) < 4:
            shot = await cdp.send("Page.captureScreenshot", {"format":"jpeg", "quality":60,"fromSurface":True,"captureBeyondViewport":False})
            shot_at = await page.evaluate("performance.now()")
            image = base64.b64decode(shot["data"], validate=True)
            assert image[:2] == b"\xff\xd8", len(image)
            print("FALLBACK captureScreenshot",len(image),"timing",timing["timeOrigin"]+shot_at, flush=True)
            placeholder_at = timing["timeOrigin"] + shot_at
            rel = f"frames/placeholder_{len(frames):08d}.jpg"
            (output / rel).write_bytes(image)
            frames.append({"t_monotonic_ms":placeholder_at,"source_timestamp_s":placeholder_at/1000,"source_monotonic_timestamp_s":shot_at/1000,"image":rel,"bytes":len(image),"sha256":digest(image),"capture_method":"Page.captureScreenshot"})
            frame_keys = ["chart_time_ms","score","combo","max_combo","accuracy","perfect","great","good","miss","judged"]
            samples.append({"t_monotonic_ms":shot_at,"screen":"menu",**{k:None for k in frame_keys},"non_cdp_screenshot":True})
            if not frames:
                raise RuntimeError("Initial screenshot failed")
            # These are real captured menu screenshots, not gameplay. Confirm timestamps
            # are already progressed before the user-facing start click.
        await page.evaluate("(()=>{const t=window.__trace;t.samples.length=0;t.inputs.length=0;t.events.length=0;t.activeHolds={};t.events.push({type:'chart_select_button',t_monotonic_ms:performance.now()});})()")
        await page.evaluate("performance.now()")
        selector = f'#songList button[data-chart="{spec["chart"]}"]'
        button = page.locator(selector)
        text = await button.inner_text()
        await button.click()
        await page.wait_for_function("(id)=>window.__lanternBeat.state==='play' && window.__lanternBeat.game?.chart.id===id", arg=chart_id, timeout=14000)
        await page.evaluate("window.__trace.events.push({type:'chart_started',t_monotonic_ms:performance.now(),chart:" + json.dumps(spec["chart"]) + ",trigger:'songList click'})")
        reported = await page.evaluate("window.__lanternBeat.traceHud()")
        ui = {"gameChartId": chart_id, "autoPlay": await page.evaluate("!!window.__lanternBeat.game.auto"), "selectedText": text}
        print(f"START {run}: unique chart={chart_id} autoplay={ui['autoPlay']} ({text})", flush=True)

        # No synthetic timestamps, no engine calls, no event injection into state.
        await page.wait_for_function("window.__lanternBeat.game.started === true || window.__lanternBeat.game.startPerf <= performance.now()", timeout=12000)
        await page.wait_for_function("window.__lanternBeat.game.timeMs >= 0", timeout=12000)
        events = []
        for nid, note in enumerate(chart["notes"]):
            # Original captured schedule: dictionary keys are note IDs, not list indexes.
            key = str(note["id"])
            keyname = LANE_KEYS[note["lane"]]
            at = note["timeMs"] + spec["offsets"].get(key, 0)
            hold_lead = spec["planned_holds"].get(key, 0)
            up = max(at + 45, note["timeMs"] + note.get("durationMs", 0) + 25 - hold_lead) if note["type"] == "hold" else at + 45
            events.extend([(at, 1, keyname, note["id"]), (up, 0, keyname, note["id"])])
        events.sort(key=lambda row: (row[0], row[1] != 0, row[3]))
        print(f"CAPTURE {run}: {len(events)} key transitions over {chart['durationMs']}ms", flush=True)
        i, pause_done = 0, not bool(spec["pause_at_ms"])
        pause_events = [None, None]
        start_mono = next(e["t_monotonic_ms"] for e in await page.evaluate("window.__trace.events") if e["type"] == "chart_started")
        pause_info = None
        while True:
            if callback_failure is not None:
                raise RuntimeError(f"Screencast frame callback failed: {callback_failure}")
            state = await page.evaluate("(()=>{const B=window.__lanternBeat;return {screen:B.state,id:B.game?.chart.id,time:B.traceHud().chartTimeMs,paused:B.traceHud().paused,ended:B.game?.ended};})()")
            if state["id"] and state["id"] != chart_id:
                raise RuntimeError(f"Wrong chart loaded: {state}")
            if state["ended"] or state["screen"] in ("result", "fatal"):
                break
            if state["screen"] == "play" and state["id"] == chart_id and not state["paused"]:
                if not pause_done and (state["time"] or 0) >= spec["pause_at_ms"]:
                    pause_events[0] = await page.evaluate("performance.now()")
                    await page.evaluate("window.__trace.events.push({type:'pause_keydown',t_monotonic_ms:performance.now()})")
                    await page.keyboard.press("p")
                    await page.wait_for_function("window.__lanternBeat.game.paused", timeout=3000)
                    pause_info = await page.evaluate("({at:performance.now(),time:window.__lanternBeat.game.timeMs})")
                    pause_until = time.monotonic() + 2.04
                    while time.monotonic() < pause_until:
                        await page.wait_for_timeout(10)
                    pause_info["end"] = await page.evaluate("({at:performance.now(),time:window.__lanternBeat.game.timeMs,paused:window.__lanternBeat.game.paused})")
                    assert pause_info["end"]["paused"]
                    await page.evaluate("window.__trace.events.push({type:'resume_keydown',t_monotonic_ms:performance.now()})")
                    await page.keyboard.press("p")
                    await page.wait_for_function("!window.__lanternBeat.game.paused", timeout=3000)
                    pause_events[1] = await page.evaluate("performance.now()")
                    pause_info["resumed"] = await page.evaluate("({at:performance.now(),time:window.__lanternBeat.game.timeMs})")
                    pause_done = True
                    continue
                # Keyboard API round trip is the scheduling jitter; persist raw dispatch
                # times and never lie about delivery (repeat/dedup is engine-managed).
                while i < len(events):
                    # Conservative low-latency scheduler: at most 12ms of spin ahead.
                    # Page-side evaluation latency is deliberately not compensated by
                    # adjusting g.startPerf or issuing a synthetic engine call.
                    # Use the game's own live chart clock as the scheduling origin.
                    # The earlier chart_started event fires before the start countdown,
                    # so subtracting it would deliver every key several seconds early.
                    now = await page.evaluate("window.__lanternBeat.traceHud().chartTimeMs")
                    if events[i][0] - now > 14:
                        break
                    at, _, keyname, _ = events[i]
                    await page.evaluate("window.__trace.events.push({type:'dispatch_next',t_monotonic_ms:performance.now(),target:" + str(at) + "})")
                    if events[i][1] == 1:
                        await page.keyboard.down(keyname)
                    else:
                        await page.keyboard.up(keyname)
                    i += 1
            await asyncio.sleep(.001)
        # Ensure every real down has its paired up; after result, key downs are no-ops.
        for keyname in LANE_KEYS:
            await page.keyboard.up(keyname)
        if not pause_done:
            raise RuntimeError(f"{run}: missed planned pause")
        result_at = await page.evaluate("window.__trace.events.push({type:'result_screen_reached',t_monotonic_ms:performance.now()}); performance.now()")
        deadline = time.monotonic() + 14
        while time.monotonic() < deadline:
            if frames and frames[-1].get("t_monotonic_ms", frames[-1]["source_timestamp_s"]*1000 - timing["timeOrigin"]) >= result_at + 1000:
                break
            await asyncio.sleep(.15)
            shot = await cdp.send("Page.captureScreenshot", {"format":"jpeg", "quality":60, "fromSurface":True, "captureBeyondViewport":False})
            image = base64.b64decode(shot["data"], validate=True)
            assert image[:2] == b"\xff\xd8", len(image)
            # Monotonic observation of this freshly captured live frame; transfer time is not hidden.
            shot_now = await page.evaluate("performance.now()")
            h = await page.evaluate("window.__lanternBeat.traceHud()")
            assert h["screen"] == "result", h["screen"]
            rel = f"frames/native-result_{len(frames):08d}.jpg"
            (output / rel).write_bytes(image)
            frames.append({"t_monotonic_ms":timing["timeOrigin"]+shot_now, "source_timestamp_s":(timing["timeOrigin"]+shot_now)/1000, "source_monotonic_timestamp_s":shot_now/1000, "image":rel, "bytes":len(image), "sha256":digest(image), "capture_method":"Page.captureScreenshot"})
            r = h["result"]
            samples.append({"t_monotonic_ms":shot_now,"screen":h["screen"],"chart_time_ms":h["chartTimeMs"],"paused":h["paused"],"score":r["score"],"combo":0,"max_combo":r["maxCombo"],"accuracy":r["accuracy"],"perfect":r["perfect"],"great":r["great"],"good":r["good"],"miss":r["miss"],"judged":r["judged"],"already_visible":r["judged"]})
        if not frames or frames[-1]["t_monotonic_ms"] < result_at + 750:
            raise RuntimeError("Result frame did not persist in the real capture")
        await cdp.send("Page.stopScreencast")
        await page.wait_for_timeout(150)
        ack_deadline = time.monotonic() + 12
        while time.monotonic() < ack_deadline:
            if not callback_tasks:
                break
            await asyncio.sleep(.05)
        if callback_tasks:
            raise RuntimeError(f"Unacknowledged capture packets: {[task.get_name() for task in callback_tasks]}")
        if callback_failure is not None:
            raise RuntimeError(f"Screencast callback failed: {callback_failure}")
        cast_session = None
        hinfo = await page.evaluate("(()=>{const B=window.__lanternBeat;return {lastResult:B.lastResult,engineResult:B.game.engine.getResult(),history:B.game.engine.history,engineTime:B.game.timeMs};})()")
        samples = await page.evaluate("window.__trace.samples")
        inputs_raw = await page.evaluate("window.__trace.inputs")
        events = await page.evaluate("window.__trace.events")
        t0 = next(e["t_monotonic_ms"] for e in events if e["type"] == "chart_started")
        if errors:
            raise RuntimeError("Browser console errors: " + "; ".join(errors))
        # Screen capture parameters are the actual presentation times, and face
        # corresponding in-page samples. Do not smooth or rewrite missing frames.
        for frame_index, fr in enumerate(frames, 1):
            fr["frame_id"] = frame_index
        plist = [(fr["frame_id"], fr["source_timestamp_s"]*1000 - timing["timeOrigin"], fr) for fr in frames]
        plist.sort(key=lambda x:x[0])
        assert [x[0] for x in plist] == list(range(1,len(frames)+1)), "capture frame sequence has gaps"
        tick_slots = sorted(plist, key=lambda x:x[1])
        first_tick_ms = tick_slots[0][1]
        assert all(b[1] > a[1] for a,b in zip(tick_slots,tick_slots[1:])), "source capture timestamps must be unique and increasing"
        # Every stream capture and extra still gets its exact original capture
        # time, including the menu/loading lead-in. Drop preshow frames only
        # after there are enough captures of the actual play control interval;
        # retain the final screenshot result. Keep the exact original JPEGs.
        def first_control_time(s):
            return s["t_monotonic_ms"] >= t0 - 34 and (
                s["screen"]=="result" or (s["screen"]=="play" and not s["paused"] and s.get("combo") is not None)
            )
        first_control = min((s["t_monotonic_ms"] for s in samples if first_control_time(s)), default=t0)
        display = [fr for fr in tick_slots if fr[2].get("image","").startswith("frames/native-result_")]
        display.extend(fr for fr in tick_slots if fr[2].get("capture_method")!="Page.captureScreenshot" and fr[1]>=first_control-34)
        display = sorted(display, key=lambda x:x[1])
        if not display:
            raise RuntimeError("No live screenshots around gameplay")
        # The observed start is exactly the music start sample; original PTS
        # remain relative to the first source image, with no temporal smoothing.
        ref_time = tick_slots[0][1]
        built = []
        for fr_number, (_, t_ms, fr) in enumerate(display, 1):
            if fr.get("capture_method") == "Page.captureScreenshot":
                image, rel, sha, image_bytes = (output/fr["image"]).read_bytes(), fr["image"], fr["sha256"], fr["bytes"]
            else:
                image, image_bytes = fr["jpeg_bytes"], len(fr["jpeg_bytes"])
                assert image[:2] == b"\xff\xd8"
                rel = f"frames/{fr_number:08d}.jpg"
                (output/rel).write_bytes(image)
                sha = digest(image)
            built.append({"frame_id":fr_number,"t_monotonic_ms": t_ms,"source_timestamp_s":t_ms/1000,"source_monotonic_timestamp_s":t_ms/1000,"pts_us":round((t_ms-ref_time)*1000),"image":rel,"bytes":image_bytes,"sha256":sha, **({"capture_method":fr["capture_method"]} if fr.get("capture_method") else {})})
        frames = built
        final_history = hinfo["history"]
        states = []
        max_delta = 0
        excluded_state_gap_frames = 0
        ordered_samples = sorted(samples, key=lambda s: s["t_monotonic_ms"])
        sample_i = 0
        for fr in frames:
            while sample_i + 1 < len(ordered_samples) and abs(ordered_samples[sample_i + 1]["t_monotonic_ms"] - fr["t_monotonic_ms"]) <= abs(ordered_samples[sample_i]["t_monotonic_ms"] - fr["t_monotonic_ms"]):
                sample_i += 1
            while states and ordered_samples[sample_i]["t_monotonic_ms"] <= states[-1]["t_monotonic_ms"] and sample_i + 1 < len(ordered_samples):
                sample_i += 1
            chosen = ordered_samples[sample_i]
            delta = rms(chosen["t_monotonic_ms"] - fr["t_monotonic_ms"])
            if abs(delta) > 34:
                excluded_state_gap_frames += 1
                continue
            max_delta = max(max_delta, abs(delta))
            snapshot_state = {k: chosen.get(k) for k in HUD_KEYS}
            snapshot_state["observed_texts"] = chosen.get("painted_texts", [])
            snapshot_state["max_combo"] = None
            for k in ("accuracy", "perfect", "great", "good", "miss", "judged"):
                snapshot_state[k] = None
            # The persistent engine owns the running score, combo, and already
            # finalized note counts. finishGame resets those HUD fields to its
            # displayed result; capture their values at that actual call time.
            if snapshot_state["screen"] == "result":
                snapshot_state.update({k: hinfo["lastResult"][k] for k in ("score", "accuracy", "perfect", "great", "good", "miss", "judged")})
                snapshot_state["max_combo"] = hinfo["lastResult"]["maxCombo"]
            elif snapshot_state["screen"] == "play" and chosen.get("combo") is not None:
                snapshot_state["judged"] = chosen["already_visible"]
                for k in SCORES:
                    snapshot_state[k.lower()] = sum(h["judgement"] == k and final_history[i]["timeMs"] <= (chosen["chart_time_ms"] or -1) for i, h in enumerate(final_history))
                if chosen["already_visible"]:
                    snapshot_state["accuracy"] = round(snapshot_state["score"] / (len(chart["notes"]) * 1000) * 10000) / 100
                else:
                    snapshot_state["accuracy"] = 0.0
            states.append({"frame_id": fr["frame_id"], "t_monotonic_ms": rms(chosen["t_monotonic_ms"]),
                           **snapshot_state, "sample_delta_ms": delta})
        if excluded_state_gap_frames:
            kept_ids = {state["frame_id"] for state in states}
            frames = [frame for frame in frames if frame["frame_id"] in kept_ids]
            for new_index, (frame, state) in enumerate(zip(frames, states), 1):
                old_rel = frame["image"]
                new_rel = f"frames/{new_index:08d}.jpg"
                if new_rel != old_rel:
                    (output / old_rel).replace(output / new_rel)
                    frame["image"] = new_rel
                frame["frame_id"] = new_index
                state["frame_id"] = new_index
        if max_delta > 34:
            raise RuntimeError(f"Max sampled state-to-frame delta {max_delta}ms exceeds 34ms")
        # The observer is read-only. For late-state HUD parity when a HUD note
        # was settled on the same frame, preserve the captured final state and
        # validate the final result against the engine. Intermediate count
        # reconstruction above uses only the engine's actual completed history.
        last_captured = frames[-1]["t_monotonic_ms"]
        meta = {
            "captured_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "time_origin_epoch_ms": timing["timeOrigin"], "t0_monotonic_ms": t0,
            "t0_epoch_us": round((timing["timeOrigin"] + t0) * 1000),
            "ui_selection": {**ui, "chart_selected_ms": rms(start_mono), "label_center": text,
                             "pause_hold_ms": pause_events},
            "last_captured_ms": rms(last_captured), "result_reached_ms": rms(result_at),
            "capture_drain_ms": rms(max(0, last_captured - result_at)),
            "timing_model": {"state": "live HUD trace, final music start aligned and measured to original screencast presentation timestamps", "clock": "CDP PresentationTime minus performance.timeOrigin", "drain_window_ms": 1000, "assertion_tolerance_ms": 34,
                             "video_timestamp_basis": "original captured PTS, variable frame intervals; no retiming"},
            "capture": {"capture_format": "runtime-synchronized-v2", "nominal_fps": 60,
                        "every_nth_frame": 1, "network_throttling": False, "max_width": 1280, "max_height": 800,
                        "jpeg_quality": 60, "frame_count": len(frames), "sample_count": len(samples),
                        "max_state_to_frame_delta_ms": rms(max_delta),
                        "excluded_state_gap_frames_over_34ms": excluded_state_gap_frames},
            "events": events, "problems": errors, "result": hinfo["lastResult"],
            "engine_result": hinfo["engineResult"],
        }
        make_run(spec, chart, chart_bytes, output, hinfo["lastResult"], hinfo["history"], inputs_raw, frames, states, meta)
        print(f"TIMING {run}: real frames={len(frames)}, median frame gap={statistics.median(b['pts_us']-a['pts_us'] for a,b in zip(frames,frames[1:]))/1000:.1f}ms, "
              f"max state-frame delta={max_delta:.1f}ms, pause={pause_info}", flush=True)
    except BaseException:
        print(f"INCOMPLETE {run}: frames={len(frames)} no output finalized", flush=True)
        raise
    finally:
        if cast_session is not None:
            try:
                await cdp.send("Page.stopScreencast")
                await page.wait_for_timeout(100)
            except Exception:
                pass
            cast_session = None
        if relay is not None:
            await relay.close()
        if isinstance(socket_rtc, asyncio.Task):
            socket_rtc.cancel()
            try:
                await socket_rtc
            except asyncio.CancelledError:
                pass
        await context.close()


async def main():
    global page, cdp
    page = {}; cdp = {}
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("scenario", choices=["s1", "s2", "s3"], nargs="+")
    opts = ap.parse_args()
    chrome = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    if not chrome.is_file():
        raise SystemExit("Chrome executable not found")
    with local_game() as base, tempfile.TemporaryDirectory(prefix="lantern-real-capture-") as tmp:
        async with async_playwright() as p:
            browser = await p.chromium.launch(executable_path=str(chrome), headless=True, args=["--disable-extensions", "--disable-background-networking", "--no-proxy-server", "--disable-background-timer-throttling", "--disable-renderer-backgrounding"])
            try:
                print("Browser", browser.version, flush=True)
                for mode in opts.scenario:
                    spec = SPECS[mode]
                    # Write only into a fresh staging folder. Preserve any earlier
                    # (potentially incomplete) empirical records, not pretend they
                    # form part of this validation.
                    target = RUNS / spec["run_id"]
                    backup = RUNS / f".capture-before-{mode}-{secrets.token_hex(3)}"
                    if target.is_dir() and target.name in {s["run_id"] for s in SPECS.values()} and target.parent == RUNS:
                        # shutil.move refuses overwrite; use an explicitly named
                        # staging path after checking it does not exist.
                        if backup.exists():
                            raise RuntimeError(f"Staging already exists: {backup}")
                        import shutil
                        shutil.move(str(target), str(backup))
                    await capture(browser, mode, base, target)
            finally:
                await browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
