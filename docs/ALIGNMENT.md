# 游玩轨迹对齐说明（ALIGNMENT）

## 目标

把「画面、状态、输入、判定」放在同一场真实游戏运行中，任一帧可互相追溯；不使用近似叙事或手填预期值。三场景共 28,959 帧，`dataset/scenarios.json` 是入口。

## 时钟与锚点

1. **浏览器单调钟**：页面 `performance.now()`，单位 ms。不随系统时间/时区跳变。
2. **画面时钟**　采集端将 CDP 时钟转换到页面相对时间。落盘的 source_timestamp_s 与 source_monotonic_timestamp_s 都等于帧 t_monotonic_ms / 1000。不能再减一次 timeOrigin。alignment.csv 的 t_monotonic_ms 取自配对状态，减去有符号 state_frame_delta_ms 即可还原帧时刻，受毫秒小数位舍入影响。
3. **展示时间**　pts_us 以各自采集候选帧的起点为基准。保留首帧为 79,922 / 65,013 / 104,968 µs。录像毫秒位置 = round((pts_us − 本场保留首帧 pts_us) / 1000)。保持可变帧率，最大量化误差 500 µs。
4. **游戏谱面时间**：`chartTimeMs` 由游戏引擎按自己的 `startPerf`/暂停补偿计算；`inputs.chart_time_ms`、`judgments.hit_chart_ms`、`states.chart_time_ms` 使用该时钟。
   结算屏也可能保留最终的谱面时间。暂停时该时钟不前进，恢复时扣除暂停间隔。
5. **输入时间**　inputs.t_monotonic_ms 为观测到事件的时刻。此次 target_note_id 均为空。逐条关联规则、偏差和例外见 [复核样例](spot-check.md)。
6. **结算屏**　采集目标等待窗口 1 秒。实际留存以 capture_meta.json 的 capture_drain_ms 为准，三个场景分别为 232.895 / 246.783 / 268.156 ms。独立截图使用常规帧名，frames.jsonl 中 capture_method=Page.captureScreenshot 的帧号依次为 9262、9992、9682。

## 帧与状态的一一对应

- `frames.jsonl` 与 `states.jsonl` 长度相等，`frame_id` 均为连续的 `1..N`。
- 每个 `states[i]` 配对的不是“离它最近的随便一帧”，而是从按单调时间排序的原始 live samples 中，为该帧选**时间距离最近**的一条，并维持所选状态的时间严格递增；若 |Δ|>34 ms，则该画面帧不入最终轨迹（元数据 `excluded_state_gap_frames_over_34ms` 记录数量），不会填一个假状态。
- `sample_delta_ms = 所选状态.t_monotonic_ms − 该帧.t_monotonic_ms`，有符号保留；最大值见 `scenarios.json.max_state_frame_delta_ms`。三场景实测为 33.954 / 33.243 / 30.108 ms，均 ≤34 ms。
- 采集主循环在真实游戏 `chartTimeMs` 上按计划调度键；这避免把游戏开始倒计时或暂停间隔误当谱面时间。S1 偏移计划（音符 id 12/17/32/37/128）在采前固定，结果引擎自己判定。

## 暂停与取消帧

- S2 的 P 键两次按下相距 2,059.9 ms。197 条 paused=true 的 play 状态样本跨 2,053.7 ms，谱面保持 53,009 ms，单调时钟与视频继续。可查 inputs、states、capture_meta.events 和 [复算摘要](trace-audit.json)。
- 三个场景结算状态分别为 12 / 15 / 23 帧。最后的 result 与保存的引擎计分一致。
- 采集排错中的不完整/较早尝试均移出最终 run 目录并在打包前删除；它们不作为交付证据。

## 判定、输入和分数的核验

`tools/validate_trace.py` 会逐 run：

- 检查每帧 image sha256 等于 `frames.jsonl.sha256`，帧、state 数量/编号/时间严格递增；
- 复算 `judgments` 的 PERFECT/GREAT/GOOD/MISS 窗口（±45/90/135）、分数权重（1000/700/400/0）、准确率、最大连击、评级和总计；
- 对照 `scenarios.json` 与 `result.json`，检验输入/状态/结果时间轴、暂停与结算一致；
- 用 PyAV 解码 `video.webm` 的全部帧，确认容器毫秒 PTS 与 `frames.jsonl.pts_us` 逐帧四舍五入相符（最大误差 ≤500µs），确认无音轨、1280×800；
- 逐行核对 `alignment.csv` 的行、三场景总数与每场景最大偏差。

## 边界

- 34 ms 是保留轨迹的准入上限；S1/S2 的实测最大偏差接近上限，但不是“精确到 34ms 以内保证”的统计置信区间。帧时间来自浏览器采集时钟，不是外部硬件时间码。
- 状态来自游戏同页的只读 HUD 探针，画面和状态的生成路径不同，故存在合理采集延迟；不宣称零延迟。
- 这是 3 个脚本化场景/1 套的轨迹；不是全谱面通关认证，也不是真人样本。
