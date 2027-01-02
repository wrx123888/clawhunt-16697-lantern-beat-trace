# 实测验证记录

验证对象：ClawHunt 订单 #16697；包名 `16697-lantern-beat-trace`。

验证日期：2026-12-26（Asia/Shanghai）。

环境：Windows 11；Python 3.12.10；PyAV 19.0.2；Pillow 13.0.0；Node.js v22.24.0；Google Chrome 158.0.8127.108；所有成片为 1280×800 VP8/WebM、无音轨。

## 只读复验（2027-01-02 增补）

`python tools/inspect_trace.py` 复算按键、判定和状态。再用 `python tools/validate_trace.py` 检查全包、逐帧视频、时钟与分数。新增输出包含 536 个精确匹配、2 个 MISS、2 个缺少按下的命中。派生数据和边界见 [抽查说明](spot-check.md)。

## 原始制作命令（仅在副本中使用，会写入证据文件）

```powershell
python tools/build_final_summary.py
python tools/encode_video.py
python tools/validate_trace.py --write-log docs/raw/validation-log.json
```

`tools/validate_trace.py` 需要 Python、PyAV 和 Pillow。命令只读验证交付，不改动数据。它读取 3 个 run 的源 JSON/JSONL 与 28,959 张 JPEG；解码 3 个 WebM 的每一帧；重算每个音符按 ±45/90/135ms 窗口得到的 PERFECT/GREAT/GOOD/MISS、分数权重、准确率、最大连击与评级；核对帧/状态 1:1、时间对齐、暂停、真实按键、最终结算、CSV 与 MANIFEST。

## 最终结果

`tools/validate_trace.py` 退出码 **0**，验证通过时的 stdout 节选（全文在 `docs/raw/validation-output.txt`）：

```text
Lantern Beat trace validator
PASS: 3/3 complete runs; finish verified against actual scores, scores and hit windows; preserved source clocks and images
[S1] s1-opening-hard opening-hard | 9267 frames; timestamp cadence checks / 93255.359ms / 99.362 fps | state-to-frame max 33.954ms < 34ms | P/G/G/M 123/1/2/2 | 124500 97.27% S
[S2] s2-rain-normal-pause rain-normal | 9999 frames; timestamp cadence checks / 100655.457ms / 99.329 fps | state-to-frame max 33.243ms < 34ms | P/G/G/M 112/0/0/0 | 112000 100.0% S
[S3] s3-longstreet-expert longstreet-expert | 9693 frames; timestamp cadence checks / 97450.479ms / 99.456 fps | state-to-frame max 30.108ms < 34ms | P/G/G/M 300/0/0/0 | 300000 100.0% S
```

逐运行结果：

| 场景 | 实际 Chrome run_id | 帧数 | 源PTS跨度(ms) | 实测均值fps | 状态-帧最大偏差(ms) | 判定 P/G/G/M | 分数 | 准确率 | 评级 | WebM最大量化误差(µs) |
|---|---|---:|---:|---:|---:|---|---:|---:|---|---:|
| S1 | s1-opening-hard | 9,267 | 93,255.359 | 99.362 | 33.954 | 123/1/2/2 | 124,500 | 97.27% | S | 498 |
| S2 | s2-rain-normal-pause | 9,999 | 100,655.457 | 99.329 | 33.243 | 112/0/0/0 | 112,000 | 100% | S | 500 |
| S3 | s3-longstreet-expert | 9,693 | 97,450.479 | 99.456 | 30.108 | 300/0/0/0 | 300,000 | 100% | S | 500 |

三场景总计为 **28,959** 帧、状态、对齐行；判定总数 **540**（128+112+300），每个谱面音符恰好被引擎结算一次（允许 hold 按实际释放先后结算）。S1 的最终结果由游戏引擎实际给出：123 PERFECT、1 GREAT、2 GOOD、2 MISS，得分 124,500、准确率 97.27%、最大连击 95、评级 S。S2 含一次约 2.049 秒的真实暂停（未从时间轴剪掉）；S3 为 300 音符全 PERFECT。

## 完整性

- `MANIFEST.sha256` 记录除自身外全部文件；生成清单后又以只读方式运行 `tools/validate_trace.py`，输出 `MANIFEST: <N>/<N> recorded files match` 并退出 0（该次 stdout 保存在包旁的 `16697-validation-after-manifest.txt`），清单自身不包含在清单内。
- 3 个 WebM 各 decoded_frames 与 `frames.jsonl` 帧数严格相等；VP8、1280×800、无音轨。
- WebM 容器只提供毫秒时间戳：每个解码帧的 PTS 与源 `frames.jsonl.pts_us` 减去本场首帧 PTS 后四舍五入到最接近毫秒后逐帧相符（允许最多 500µs；实际最大 498/500/500µs）。未量化的 Chrome screencast 源 PTS 仍保留在 `frames.jsonl` 与 `dataset/alignment.csv`。校验器会拒绝超过 500µs 的误差。
- `dataset/alignment.csv` 有 28,959 行；三个 run 的行数、序号、源 PTS、最大状态-帧偏差与 `scenarios.json` 及原始 JSONL 一致。
- 生成的 `docs/raw/validation-log.json` 保存逐项机读统计；`docs/raw/encode-video.txt` 保存最终编码摘要。

## 采集事实与残余边界

- 3 个 run 由 Python Playwright 驱动本机 Chrome，在真实游戏页面用真实按键输入；`autoPlay=false`，不是引擎自动打分，也不是渲染动画或手填结果表。S1 在录制前预先保存有意的偏移表，由引擎的实际判定产生非 PERFECT/MISS；S2 实测 P 键暂停并恢复；S3 全 PERFECT。
- 状态 HUD 来自同页只读探针，与 Chrome screencast 是两条采集路径；对齐误差上限为 34ms，实测最大 33.954/33.243/30.108ms，不宣称零延迟。源 screencast 存在少量掉帧/长间隔，原始 gap 和估计掉帧数在 `docs/raw/validation-log.json` 与 `capture_meta.json` 诚实保留，不补造帧。
- 视频无音轨（不伪称有录屏声音）；这是 3 个脚本化场景/1 套的轨迹包，不是真人试玩、全曲包通关证明或商业效果证明。
- 最终打包前的旧版验证输出/失败排查记录不包含在 MANIFEST；原始输出保留在 `docs/raw/validation-output.txt`，新增检查以当前脚本和索引为准。
