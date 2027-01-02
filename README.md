# 灯影节拍 · 独立中型项目游玩轨迹包

ClawHunt 订单 **#16697** · 独立中型项目 · 游玩轨迹 · 订单难度中等。三张谱面分别使用困难、中等、专家档。
**[抽查六个案例](docs/spot-check.md) · [下载离线查看页](inspect.html) · [逐条判定](dataset/note-links.csv) · [逐条输入](dataset/input-links.csv) · [验收表](docs/acceptance-matrix.md)**

原创四轨节奏游戏《灯影节拍》共 3 个真实 Chrome 场景，28,959 帧和同量状态，1,090 条输入事件，540 条判定。按下精确关联 536 条，另有 2 个 MISS、2 个末音缺少按下记录。2027-01-02 增补索引及证据复算，保留原始录制。查看页需要单独下载后在本机打开。

## 一眼看懂

- 直接看录像：`dataset/runs/<run_id>/video.webm`（1280×800，VP8/WebM，按原始采集 PTS 编码，无音轨；不是屏录音轨，不伪造音频）。
- 看三个场景的分数与文件绑定：`dataset/scenarios.json`。
- 每个场景都有：`video.webm`、`frames.jsonl`、`states.jsonl`、`inputs.jsonl`、`judgments.jsonl`、`result.json`、`capture_meta.json`、`frames/00000001.jpg…`。
- 快速复核：在包根目录运行 `python tools/validate_trace.py`（需要本机 Python、PyAV、Pillow；无需联网）。
- 如需重新采集，请先复制全包到单独的工作目录。采集会移动旧 run 并生成新记录。命令为 `python tools/record_real_chrome.py s1 s2 s3`（需要本机 Chrome 和 Playwright；不是提交给评审必跑项）。
- **材料性质**：这是脚本化真实键盘输入的游戏游玩取证，不是真人试玩，也不是渲染动画；没有声称商业价值、真人操作手感或全曲包。

## 三场景与实测结果

| 场景 | 谱面 | 音符 | P / G / G / M | 分数 | 准确率 | 最大连击 | 评级 | 帧数 | 状态-画面最大偏差 |
|---|---|---:|---|---:|---:|---:|---|---:|---:|
| S1 | opening / hard | 128 | 123 / 1 / 2 / 2 | 124,500 | 97.27% | 95 | S | 9,267 | 33.954 ms |
| S2 | rain / normal（暂停一次） | 112 | 112 / 0 / 0 / 0 | 112,000 | 100% | 112 | S | 9,999 | 33.243 ms |
S1 记录预设偏移后的实际判定。S2 在谱面 53,009 ms 暂停再恢复。S3 完成 300 音符并记录 602 个事件，含末尾清理抬键。三场景均从歌曲列表进入，autoPlay=false。

S1 的判定差异不是 P 图或手填：最后一击、两个弱拍和 hold 释放等偏移在录制前写入 `capture_meta.json` 的计划，由真实键盘事件触发实际判定，因而留下 GREAT/GOOD/MISS。S2 在谱面约 53,009 ms 处按下真实 `P` 键暂停约 2.05 秒，再按 `P` 继续，直到结算屏。S3 用 600 次真实键盘按下/抬起完成 300 音符长谱。三场景均为 `autoPlay=false`，由歌曲列表实际点击进入。

## 目录与类型

| 路径 | 类型 | 用途 |
|---|---|---|
| `dataset/scenarios.json` | JSON | 3 个场景清单：谱面哈希、分数、计数、帧数、暂停时长、最大对齐偏差、库存 |
| `dataset/alignment.csv` | CSV | 全部 28,959 行状态↔画面一一映射：`run_id,frame_id,pts_us,t_monotonic_ms,state_frame_delta_ms` |
| `dataset/runs/<run_id>/video.webm` | WebM/VP8 | 真实 Chrome `Page.startScreencast` JPEG 按原 PTS 编码（WebM 毫秒量化），无重定时、无音轨 |
| `dataset/runs/<run_id>/frames.jsonl` | JSONL | 每帧 `frame_id, pts_us, t_monotonic_ms, source_timestamp_s, image, sha256` |
| `dataset/runs/<run_id>/states.jsonl` | JSONL | 与每一帧严格 1:1 的 HUD 状态快照（时间、分数、连击、准确率、判定计数、暂停） |
| `dataset/runs/<run_id>/inputs.jsonl` | JSONL | 按键事件的单调时间、谱面时间、键名、方向、lane。目标音符等可空字段在本批未提供关联值 |
| `dataset/runs/<run_id>/judgments.jsonl` | JSONL | 引擎对每个谱面音符的最终判定、误差、分数、结算时间、原因 |
| `dataset/runs/<run_id>/result.json` | JSON | 结算屏对应的观察结果读数，并绑定谱面哈希和输入方式 |
| `dataset/runs/<run_id>/capture_meta.json` | JSON | 原始采集参数、Chrome/采集版本、时钟锚点、计划偏移、暂停事实、对齐统计、事件、错误 |
| `dataset/runs/<run_id>/frames/*.jpg` | JPEG | 实际屏幕截图，共 28,959 张，1280×800 |
| `dataset/schema/*.schema.json` | JSON Schema | 5 种数据记录的字段类型与必填约束说明 |
| `snapshot/game/` | 可运行 Web 游戏 | 冻结基线：12 张谱面 + 产生这些轨迹的同一版 `main.js`（含只读 HUD 探针） |
| `tools/record_real_chrome.py` | Python | 复跑脚本：Playwright 驱动本机 Chrome，真实键鼠事件、CDP screencast 与同步采样 |
| `tools/capture_trace.mjs` | Node | 竞标时承诺的同名入口；把 `s1`/`s2`/`s3` 参数转发给 `record_real_chrome.py` |
| `tools/build_final_summary.py` | Python | 从三个 run 的实测结果生成 `scenarios.json` 与 `alignment.csv` |
| `tools/encode_video.py` | Python | 把原始 JPEG 帧按 PTS 编成 VP8/WebM；不改状态时间轴 |
| `tools/validate_trace.py` | Python | 全量只读验证：结构、哈希、判定与计分、状态对齐、视频 PTS 与 CSV |
| `docs/ALIGNMENT.md` | Markdown | 三路时钟模型、容差、暂停及取消的帧如何对齐 |
| `docs/VERIFICATION.md` | Markdown | 实测命令、环境、结果与已知限制 |
| `docs/acceptance-matrix.md` | Markdown | 对四个验收点的逐条对照 |
| `docs/raw/` | 文本 | 本轮真实命令输出（UTF-8） |
| `SOURCES.md`、`LICENSE.md` | Markdown | 原创来源、第三方依赖边界与交付授权 |
| `MANIFEST.sha256` | SHA-256 清单 | 除自身之外全部文件的哈希与相对路径 |

## 一条命令复验

```powershell
cd 16697-lantern-beat-trace
python tools/validate_trace.py
```

实测结果见 `docs/raw/validation-output.txt` 和 `docs/VERIFICATION.md`。验证脚本会读取 28,959 张实际 JPEG 并核验哈希；解码 3 个 WebM 的每一帧，核对 WebM 毫秒 PTS 与源微秒 PTS 在四舍五入范围内逐帧一致（实测最大误差 500µs）；并逐条复算判定窗口、分数、准确率、连击和最终结算。

## 轨迹如何读

一条帧记录不是孤立截图，而是四轴对齐：
2. 每个 run 的源 pts_us 以编码前候选帧时钟为基准，保留首帧并非零。录像毫秒位置为 round((pts_us − 本场首帧 pts_us) / 1000)，量化误差 ≤500 µs。
3. 保留的 source_timestamp_s、source_monotonic_timestamp_s 都是相对页面时钟的秒数，乘 1000 得帧 t_monotonic_ms。alignment.csv 中同名 t_monotonic_ms 属于配对状态。
2. `pts_us` 是该帧相对首帧的源展示时间（微秒）；WebM 容器时间戳以毫秒存储，与源值四舍五入到最接近的毫秒（最大误差 ≤500µs，原微秒值保留在 `frames.jsonl`）；
3. `t_monotonic_ms` 是页面 `performance.now()` 时钟；`t_monotonic_ms = 源取帧时间戳×1000 − performance.timeOrigin`，保留原 screencast 时钟；
4. `inputs.chart_time_ms` 和 `judgments.hit_chart_ms` 是同一场游戏在 `chartTimeMs` 上的输入/命中时刻。`sample_delta_ms` 是该帧选到的 HUD 快照与帧采集时间的差（全部 |δ|≤34 ms）。

暂停期间 `chart_time_ms` 不变，`t_monotonic_ms` 继续走；`pause_keydown` / `resume_keydown` 与 `states.paused` 可查；`capture_meta.pause_seconds` 为配置值，实测按下间隔见 `docs/trace-audit.json`，不把暂停时间算作游戏时长。**34 ms 是承诺的上限，不是调成的常见值**：元数据给出每场景实际最大偏差。完整维护人/审阅者可以只拿 `alignment.csv + frames.jsonl + states.jsonl` 定位任何一帧。

## 版本、来源、授权与边界

- 数据与画面均来自本次在本机 Chrome **158.0.8127.108** 的 `Page.startScreencast` 与页面只读 HUD 探针；不是手写或合成的“预期状态”。
- 原始源码、谱面、画面、程序化音效与文档均为本包原创（详见 `SOURCES.md`）。运行时无 CDN/外链素材；为复跑而用的 Playwright/PyAV/Pillow 只在工具环境，不随包分发。
- 可供量 **1 套**（每套 3 场景）；不冒充可批量交付，也不把旧订单包当成本包。
- 三场景均为脚本化真实输入；没有真人主观测试，不声称“已全曲通关”或“含录音音轨”。WebM 无音轨。
- 授权见 `LICENSE.md`；哈希见 `MANIFEST.sha256`。如叙述与实测冲突，以 JSON/原始文件和 `tools/validate_trace.py` 实际退出码为准。
