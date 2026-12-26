# 游玩轨迹对齐说明（ALIGNMENT）

## 目标

把「画面、状态、输入、判定」放在同一场真实游戏运行中，任一帧可互相追溯；不使用近似叙事或手填预期值。三场景共 28,959 帧，`dataset/scenarios.json` 是入口。

## 时钟与锚点

1. **浏览器单调钟**：页面 `performance.now()`，单位 ms。不随系统时间/时区跳变。
2. **screencast 帧时钟**：CDP `Page.screencastFrame.metadata.timestamp` 为 Unix 秒；映射 `t_monotonic_ms = timestamp*1000 − performance.timeOrigin`（timeOrigin 在导航前读取）。保留 `source_timestamp_s` 与 `source_monotonic_timestamp_s`；不取“消息到达 Node 的时间”冒充拍摄时间。
3. **展示时间**：`pts_us = round((t_monotonic_ms − 参考时间) × 1000)`，参考时间是 S1 的计分输入前一个画面时刻；对每一 run 首帧归零编码。`encode_video.py` 把源 `pts_us` 四舍五入到最接近的毫秒后写入 VP8/WebM 容器（WebM 的毫秒分辨率），不重采样、不恒定帧率补齐。未量化的源微秒值保留在 `frames.jsonl`，实测最大量化误差 500µs。
4. **游戏谱面时间**：`chartTimeMs` 由游戏引擎按自己的 `startPerf`/暂停补偿计算；`inputs.chart_time_ms`、`judgments.hit_chart_ms`、`states.chart_time_ms` 使用该时钟。
   `states.chart_time_ms` 只在 `play` 画面有值；暂停时不前进，恢复时计入暂停间隔。
5. **真实输入时间**：`inputs.t_monotonic_ms` 是 `keydown/keyup` 事件到达页面的 `performance.now()`；`inputs.seq` 保持事件顺序，`target_note_id` 仅由观察者按引擎当时的待判定状态读取，不改写引擎。
6. **结算屏**：游戏到达 `screen=result` 后，除 `startScreencast` 原帧，还用 `Page.captureScreenshot` 独立抓一次真实 result 画面（保存为 `frames/native-result_*.jpg`）；最终帧保留到结果出现后至少 1 秒。

## 帧与状态的一一对应

- `frames.jsonl` 与 `states.jsonl` 长度相等，`frame_id` 均为连续的 `1..N`。
- 每个 `states[i]` 配对的不是“离它最近的随便一帧”，而是从按单调时间排序的原始 live samples 中，为该帧选**时间距离最近**的一条，并维持所选状态的时间严格递增；若 |Δ|>34 ms，则该画面帧不入最终轨迹（元数据 `excluded_state_gap_frames_over_34ms` 记录数量），不会填一个假状态。
- `sample_delta_ms = 所选状态.t_monotonic_ms − 该帧.t_monotonic_ms`，有符号保留；最大值见 `scenarios.json.max_state_frame_delta_ms`。三场景实测为 33.954 / 33.243 / 30.108 ms，均 ≤34 ms。
- 采集主循环在真实游戏 `chartTimeMs` 上按计划调度键；这避免把游戏开始倒计时或暂停间隔误当谱面时间。S1 偏移计划（音符 id 12/17/32/37/128）在采前固定，结果引擎自己判定。

## 暂停与取消帧

- S2 在真实谱面约 53,009 ms 处发 `keydown P`，`states.paused=true` 时暂停真实继续约 2.049 s，再发 `P` 恢复；`capture_meta.events` 有 `pause_keydown`/`resume_keydown`，`capture_meta.pause` 有暂停/恢复时的真实时间与 chartTime。暂停期间 `screencast` 没有停止：真实帧照常编码，state 的 chartTime/分数保持不变，单调时间继续。视频时间轴因此同样包含这约 2 秒，不从录像中删除。
- `result_at` 结算后额外等待 1 s 再停 `Page.stopScreencast`；`frames` 包含结算屏帧，故 `last state=result` 与 `result.json` 一致。
- 采集排错中的不完整/较早尝试均移出最终 run 目录并在打包前删除；它们不作为交付证据。

## 判定、输入和分数的核验

`tools/validate_trace.py` 会逐 run：

- 检查每帧 image sha256 等于 `frames.jsonl.sha256`，帧、state 数量/编号/时间严格递增；
- 复算 `judgments` 的 PERFECT/GREAT/GOOD/MISS 窗口（±45/90/135）、分数权重（1000/700/400/0）、准确率、最大连击、评级和总计；
- 对照 `scenarios.json` 与 `result.json`，检验输入/状态/结果时间轴、暂停与结算一致；
- 用 PyAV 解码 `video.webm` 的全部帧，确认容器毫秒 PTS 与 `frames.jsonl.pts_us` 逐帧四舍五入相符（最大误差 ≤500µs），确认无音轨、1280×800；
- 抽查 `alignment.csv` 的行、三场景总数与每场景最大偏差。

## 边界

- 34 ms 是保留轨迹的准入上限；S1/S2 的实测最大偏差接近上限，但不是“精确到 34ms 以内保证”的统计置信区间。帧时间来自浏览器采集时钟，不是外部硬件时间码。
- 状态来自游戏同页的只读 HUD 探针，画面和状态的生成路径不同，故存在合理采集延迟；不宣称零延迟。
- 这是 3 个脚本化场景/1 套的轨迹；不是全谱面通关认证，也不是真人样本。
