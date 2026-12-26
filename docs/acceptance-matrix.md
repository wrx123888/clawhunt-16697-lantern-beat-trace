# 验收逐项对照（订单 16697）

| 任务要求 | 本包交付 |
|---|---|
| 1. 交付一套「游玩轨迹·独立中型项目」材料，并附结构/格式说明 | 本包 `dataset/scenarios.json` + 3 个 run、28,959 帧；结构在 `README.md` 目录表；逐文件格式在 `dataset/schema/*.schema.json` 和 `docs/ALIGNMENT.md` |
| 2. 三要素可对齐：截屏、操作、状态/判定，能定位到版本与场景 | S1/S2/S3 各 run 有真实截图、`inputs.jsonl`、`states.jsonl`、`judgments.jsonl`、`result.json`；`frames.jsonl` 以 SHA-256 绑定图像，`alignment.csv` 给出 `frame_id↔pts_us↔monotonic↔state`；`capture_meta.json` 固定 Chrome 版本、谱面哈希、采集参数、输入计划 |
| 3. 写明可供量 | `scenarios.json.availability = {"sets_available_for_this_order":1,"scenarios_per_set":3}`；`README.md` 也写明 1 套/3 场景；不冒充更多库存 |
| 4. 附来源与授权说明 | `SOURCES.md` 逐项来源、工具边界、脚本化性质；`LICENSE.md` 永久可再许可授权；`MANIFEST.sha256` 全量文件哈希 |

## 场景与实测

| 场景 | 谱面 | 真实键盘输入 | 结果 | 最大对齐偏差 |
|---|---|---|---|---:|
| S1 | opening/hard 128 音符 | 256 次键转变；含录前计划内的 GREAT/GOOD/MISS | 124,500 / 97.27% / S | 33.954 ms |
| S2 | rain/normal 112 音符 | 224 次键转变；约 53,009 ms 处暂停约 2.05 秒后恢复 | 112,000 / 100% / S | 33.243 ms |
| S3 | longstreet/expert 300 音符 | 600 次键转变；无自动播放 | 300,000 / 100% / S | 30.108 ms |

三个 run 均 `autoPlay=false`，实际点击 songs 列表按钮进入；每个 input/判定/状态都来自引擎运行现场。完整验证命令与结果见 `docs/VERIFICATION.md`、`docs/raw/`。

## 诚实边界

这是脚本化真实浏览器输入，不是真人样本；不含音轨；只覆盖上表三个场景；没有声称商业价值、全曲包或外部硬件级时间码。S1 的差异是设计过的晚放/释放计划，不是声称随机误差。真实采集过程中的失败尝试没有进入最终目录。
