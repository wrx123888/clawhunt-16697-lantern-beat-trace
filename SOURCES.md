# 来源与授权（SOURCES）

## 1. 权属与任务

《灯影节拍》独立中型项目游玩轨迹包由交付方为 ClawHunt 订单 **#16697**（problem 16697，游玩轨迹·独立中型项目·中等）原创完成并整理。包内代码、谱面、画面、截图、采集数据、工具、文档与哈希均为本次交付产生，或来自交付方同一原创作品的冻结快照；不含他人作品、客户隐私、账号或凭证。

## 2. 逐项来源

| 内容 | 位置 | 来源/生成方式 | 第三方素材 |
|---|---|---|---|
| 游戏规则/引擎/输入/渲染/音效 | `snapshot/game/src/*.js`、`styles.css` | 本项目原创：四轨，±45/90/135 ms，四档判定，S/A/B/C/D，Canvas 2D，Web Audio 合成 | 无位图、无录音、无外链字体 |
| 12 张谱面与索引 | `snapshot/game/charts/**` | 原创四轨编曲，固定种子确定性生成；S1/S2/S3 实际打的是其中 opening/hard、rain/normal、longstreet/expert | 无 |
| 轨迹采集 | `dataset/runs/**` | 本机 Chrome 158 真实运行 `snapshot/game`；Playwright `page.keyboard` 发送真实键，CDP `Page.startScreencast` 取真实帧；HUD 只读 observer 采样 | 无 |
| `frames/*.jpg`、`video.webm` | 每个 run 内 | 前者是 Chrome 原始帧 JPEG；后者由 `tools/encode_video.py` 按原 `pts_us` 编成 VP8，未重定时 | 无 |
| 判定、输入、状态、汇总 | `dataset/runs/**/*.jsonl`、`result.json`、`scenarios.json`、`alignment.csv` | 从真实运行的引擎历史、观察者采样和实测元数据生成；汇总由 `build_final_summary.py` 生成 | 无 |
| 复放/验证工具 | `tools/*.py` | 本次编写：采、汇总、编码、只读验证 | Python/PyAV/Pillow/Playwright 只在工具环境 |
| 文档/截图审阅材料 | `docs/`、本文件、`LICENSE.md` | 本次手写、对照实际数据 | 无 |

## 3. 场景与数据真实性

- 三个场景都是**脚本化真实浏览器输入**，不是真人试玩：Playwright 调度的真实 `keydown/keyup` 进入游戏原有 input/engine，`autoPlay=false`；未调用引擎自动判定、未注入判定结果。S1 的少量 GREAT/GOOD/MISS 来自录制前写在 `capture_meta.offsets_by_note` 的晚放计划；输入/判定文件保留实际引擎结果。
- 画面来自本机 Chrome `Page.startScreencast` 的实际 JPEG，不含合成画面。`video.webm` 是原始顺序视频帧的 VP8 编码，无音轨；游戏音效由浏览器 Web Audio 实时合成，本采集不替换、不添加音轨。
- 每个状态与它对应的真实画面在同一次运行中采集；对齐方法、误差与暂停见 `docs/ALIGNMENT.md`；实测数字见 `dataset/scenarios.json` 与 `docs/VERIFICATION.md`。

## 4. 依赖与可复现边界

- `snapshot/game/` 运行零 npm 依赖、无 CDN、无远程字体/图片；`python -m http.server` 或任意静态服务即可打开。
- 要复跑本机采集，使用 Windows + Chrome 158（脚本默认 `C:\Program Files\Google\Chrome\Application\chrome.exe`）+ Python 3.12 + Playwright。数据汇总/验证用 Python 标准库、PyAV 19.0.2、Pillow 13.0.0；均不随包分发二进制。
- 复核交付数据只需 `python tools/validate_trace.py`，不需要联网，也不需要复跑 Chrome。重现采集的原始事件是时间敏感的，结果数值（如 maxδ）可能自然浮动。
- 本包可复现的是这 3 个场景/1 套；不外推到其余 9 张谱面、真人操作或音轨录屏。

## 5. 授权

2027-01-02 增补的索引、查看器、脚本与说明由交付方使用 AI 辅助开发。缩略图由本包原始 JPEG 经 Pillow 等比缩小，未引入第三方图片或新录制。原始输入的不完整处见 `docs/spot-check.md`。下列许可同样覆盖本次新增内容。

依 `LICENSE.md`，交付方授予客户及 ClawHunt 平台方永久、全球、不可撤销、非独占、免版税、可再许可的许可，可用于研究、评测、训练、复制、修改、发布、分发和商业化等任何目的。逐项来源与哈希见本文件及 `MANIFEST.sha256`。
