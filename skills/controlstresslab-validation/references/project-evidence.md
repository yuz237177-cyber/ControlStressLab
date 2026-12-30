# ControlStressLab 项目证据索引

快照日期为2026-11-16。下面的路径以仓库根目录为起点。使用时核对文件和目标状态。

## 本次目标与阈值

- `docs/FIVE_PERCENT_TARGET.json` 保存用户确认的0.10秒与5 N范围。`docs/FIVE_PERCENT_TARGET_020_HISTORY.json` 保存0.20秒历史目标。按正在讨论的物理域选择相应证据。
- `docs/PREVIEW_TENTH_FRESH_R4_PROTOCOL.md` 保存第四轮方案、预算、噪声及工况种子。用0.5–12秒窗口内原外部参考的NRMSE。归一化尺度为0.5 m，门槛为0.05，实际动作变化率上限为2/s，请求截断比例上限为0.1，并检查求解和残差。12条120秒恢复单独检查最后10秒的最大绝对偏差，门槛0.01 m。
- 本任务允许参考预见和提前动作。对象真实质量、状态及未来扰动由仿真器持有。冻结方案使用4 mm内部参考偏置，评分仍使用原外部参考。

## 历史证据的适用范围

| 证据 | 结果 | 路径 |
|---|---|---|
| 第四轮已观察开发 | 596/596通过 | `outputs/preview-tenth-second-2026-11-03/duration-prior/full/summary.json` |
| 第四轮冻结后的新工况 | 172/172通过，最坏4.992039%，最大动作1.587777/s | `outputs/preview-tenth-second-2026-11-03/validation-r4/summary.json` |
| 第四轮120秒恢复 | 12/12通过，最大尾段偏差约4.00 mm | `outputs/preview-tenth-second-2026-11-03/long-r4/summary.json` |
| 第四轮专项补测 | 与第四轮相同的冻结参数，96条中93条通过，最坏5.279773%，全部动作及数值门槛通过 | `outputs/preview-r4-margin-noise-01/summary.json` |

首次至第三次冻结验收分别通过170/172、168/172、171/172。见 `docs/PREVIEW_TENTH_SECOND_CHECKPOINT.md`。第四轮通过范围与补测的反例应并列给出。专项补测是12种物理工况各复用8条噪声，共96条仿真。它提供指定压力范围内的反例，适合后续回归和分层噪声检查。

专项补测三条超标都是7.8秒出现的−2 N扰动。重对象1.8 kg、长脉冲2.4秒有两条，最坏5.279773%。重对象最坏轨迹60.4%的平方误差出现在扰动期间，约38%在扰动前。轻对象0.5 kg、短脉冲0.6秒有一条，5.079149%，约29.9%的平方误差发生在扰动结束后。见 `docs/PREVIEW_R4_MARGIN_RESULTS.md`。

## 优先打开的文件

- 原验收和图表走 `docs/PREVIEW_TENTH_SECOND_RESULTS.md` 以及 `outputs/preview-tenth-second-2026-11-03/report/report.html`。冻结记录和验收凭据是该输出根下的 `frozen-r4/selection.json`、`frozen-r4/validation-receipt.json`。
- 余量复核走 `docs/PREVIEW_R4_MARGIN_PROTOCOL.md`、`outputs/preview-r4-margin-noise-01/plan.json`、`results.json`、`report.html` 和 `independent-raw-audit.json`。每条记录的 `trace_file` 相对补测输出根，旁边的 `observer.csv` 保存估计与求解记录。
- 原图报告属于历史验收快照。追加研究用新的输出根，原始输出和冻结证据需要继续保持可复算。

## 已有实现

- 单次冻结回放用 `Start-Preview-010-Research.cmd`。命令行使用项目的研究 Python 执行 `scripts/run_preview_010.py`，默认读 `configs/research-preview-010.json`。用 `--case` 提供一个合法实验 JSON，`--output` 指向尚不存在的目录。用已经观察过的输入回放只用于复现或诊断。
- `scripts/study_preview_r4_margin.py` 是已完成补测的设计与运行示例，输出目录固定。设计新一批前创建新目录和新种子，再沿用 `frozen_preview_evaluation.py` 与 `study_preview_tenth_second.py` 中的评价逻辑。
- `scripts/audit_preview_tenth_second.py` 提供独立复算。对于不同输出根，查看 `audit(folder)` 和用于解析 `trace_file` 的 `OUT`。使用独立环境并核对复算样本数和证明范围。`scripts/report_preview_r4_margin.py` 根据已审计数据生成两组PNG/SVG及HTML。
