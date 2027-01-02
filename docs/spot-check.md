# 从一条按键查到一次结算

2027-01-02 复核版 · 订单 #16697 · 游玩轨迹 1 套，3 场景。原始采集保留在提交 `72b67b376a40a9262580beba41f38c5bbf1c63b9`。本次对同一录制重新计算关联，没有重录或填补按键。

**最快的读法**　单独下载 [inspect.html](../inspect.html) 后在本地打开。页面自带 540 条判定和关联帧缩略图，不联网。切换场景可按音符编号查找，“查看 4 条例外”直达所有缺乏精确按下关联的行。GitHub 文件预览不会运行 HTML。下表和 CSV 均可直接读取。

|场景与音符|按下序号 → 最近帧|首次观察到结算的帧|录像位置|判定与该帧累计分|
|---|---|---|---|---|
|S1 #12|D 24 → 1358|[1358](../dataset/runs/s1-opening-hard/frames/00001358.jpg)|13.985 s|GREAT · 12,700|
|S1 #15 长按|D 28 → [1461](../dataset/runs/s1-opening-hard/frames/00001461.jpg)|[1524](../dataset/runs/s1-opening-hard/frames/00001524.jpg)|15.645 s|PERFECT · 15,700|
|S1 #32|无命中|[3099](../dataset/runs/s1-opening-hard/frames/00003099.jpg)|31.400 s|MISS · 30,100|
|S2 #112|未记录到按下|[9985](../dataset/runs/s2-rain-normal-pause/frames/00009985.jpg)|100.350 s|PERFECT · 112,000|
|S3 #180|F 358 → 6050|[6051](../dataset/runs/s3-longstreet-expert/frames/00006051.jpg)|60.915 s|PERFECT · 180,000|
|S3 #300|未记录到按下|[9671](../dataset/runs/s3-longstreet-expert/frames/00009671.jpg)|97.120 s|PERFECT · 300,000|

### 两个时刻的差别

![S1 #15 按下附近原帧](../dataset/runs/s1-opening-hard/frames/00001461.jpg)

S1 #15 在谱面 11,999 ms 按下。长按完成后，引擎在 12,626 ms 结算。两张图分别取按下最近帧、首次观测到判定计数增加的配对帧。HUD 绘制、JPEG 采集与状态采样异步，帧上文字有可能稍后更新。

![S1 #15 结算附近原帧](../dataset/runs/s1-opening-hard/frames/00001524.jpg)

### 如何复算

- [input-links.csv](../dataset/input-links.csv) 逐条覆盖 1,090 个事件，含抬起、清理按键和暂停。以单调时钟夹取前后两帧，等距取前帧。最近帧绝对误差上限实测 10.987 ms。输入与帧的距离、状态与帧的距离、引擎结算到采样的谱面时间差是三种不同量。
- [note-links.csv](../dataset/note-links.csv) 逐条覆盖 540 个引擎判定。只在相同场景、相同轨道、相同命中谱面毫秒出现唯一按下事件时标记 `exact`。长按用按下时刻关联输入，用完成时刻定位结果。取 `states.judged ≥ judgment_seq + 1` 的首行，按截至此行的判定总数复算累计分。和弦可以共用一帧。全部结算的首次观测差为 0–9 ms。
- 两张 CSV 的 `input_seq` 和 `judgment_seq` 从 0 开始，对应原 JSONL 的行号减 1。`frame_id` 从 1 开始，等于帧与状态的行号。文件均为 UTF-8。录像位置以每个 WebM 首帧为零，单位毫秒。
- [分场景统计](trace-audit.json) 同时列出谱面哈希、输入方向、未关联按下、结算屏样本数和暂停段。S2 的 P 键序号为 128 和 130，相隔 2,059.9 ms。[第 5562 帧](../dataset/runs/s2-rain-normal-pause/frames/00005562.jpg) 至 [第 5758 帧](../dataset/runs/s2-rain-normal-pause/frames/00005758.jpg) 共 197 条暂停状态，谱面停在 53,009 ms，得分为 64,000。
- 运行 `python tools/inspect_trace.py`，用 Python 标准库重算两表和 JSON 并逐字节比对。全量校验另运行 `python tools/validate_trace.py`。若在副本上重建派生文件，可运行 `python tools/inspect_trace.py --build`，缩略图使用 Pillow 13.0.0。不同 JPEG 编码版本可能造成压缩字节差异。

### 四条例外和可用范围

S1 的 #32、#128 为引擎 MISS，不关联成功按键。#32 同轨的序号 62 在 28,433 ms 才按下，已晚于判失时刻 28,386 ms。S2 #112 和 S3 #300 有命中历史、状态和结算，但缺少可核对的按下。采集脚本在进入结算屏后过滤非 P 的 keydown，现有记录无法独立证明遗漏原因。派发计划、松开和结算得分都不能代替按下时间戳。需要严格一一配对时请筛选 `link=exact`，共 536 条。完整计分和漏击研究应保留全部 540 行。

### 版本变更与权利

补充两表、离线查看器和复验程序，修正难度、事件总数、时间基准与结算帧说明。审核依据见 [四项验收表](acceptance-matrix.md)、[素材出处](../SOURCES.md) 与 [训练评测及改写许可](../LICENSE.md)。
