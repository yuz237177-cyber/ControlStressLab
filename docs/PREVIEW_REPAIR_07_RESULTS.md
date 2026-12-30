# 第七组 · 短脉冲制动与重质量加载识别

2026-12-29。**C34 通过 1,716/1,716 条开发回归、320/324 条冻结后短时新输入和 12/12 条长时恢复，仍未达到逐条 NRMSE ≤ 5% 的目标。** 同输入 C29 通过 318/324。C34 修复了两条短脉冲，无新增超标。最坏 NRMSE 仍为 5.790526%。保留研究回放，桌面默认控制器与启动入口不变。

[离线报告与逐拍回放](../outputs/preview-repair-07/report.html) · [实验协议](PREVIEW_REPAIR_07_PROTOCOL.md) · [冻结回执](../outputs/preview-repair-07/frozen/validation-receipt.json) · [逐条指标](../outputs/preview-repair-07/fresh-metrics.csv) · [实跑失败记录](../outputs/preview-repair-07/all-failures.csv) · [全部退步](../outputs/preview-repair-07/regressions.csv) · [交付核验](../outputs/preview-repair-07/delivery-checks.json)

## 同输入结论

编号取自本组 [fresh 计划](../outputs/preview-repair-07/fresh/plan.json)，从 0 开始。前 292 条沿用第六组的分组结构，随机种子已更换。第六组旧输入已纳入开发，不能把跨组通过数的变化当作控制器效应。

| 冻结后的组别 | C29 通过 | C34 通过 | 平均 NRMSE，C29 → C34 | 最大 NRMSE，C29 → C34 |
|---|---:|---:|---:|---:|
| 域内 128、角点 32、无载 12 | 172/172 | 172/172 | 2.337543% → 2.335662% | 4.756767% → 4.519102% |
| 边界换噪声 | 96/96 | 96/96 | 3.826926% → 3.806710% | 4.938719% → 4.845126% |
| 7.20、7.50、7.70 s 加载 | 20/24 | 20/24 | 4.402742% → 4.375905% | 5.790526% → 5.790526% |
| 前 292 条合计 | 288/292 | 288/292 | 2.996945% → 2.986985% | 5.790526% → 5.790526% |
| 追加压力检查 | 30/32 | 32/32 | 4.141067% → 4.021857% | 5.051641% → 4.859630% |
| **全部短时** | **318/324** | **320/324** | **3.109945% → 3.089195%** | **5.790526% → 5.790526%** |

C29 实跑 324 条。C34 实跑 110 条，其中 82 条触发临时切换，其他 214 条独立核验恒等分支并复用基线。51 条改善、242 条持平、31 条退步。新输入 #283 退步最多，从 3.496966% 升至 3.641432%。96 条正向、28 条无载以及 80 条 1.8 kg 工况相对 C29 均持平。分组有交叉。[分组指标](../outputs/preview-repair-07/grouped-metrics.json) · [配对图](design/preview-repair-07-fresh.svg) · [验收复用证明](../outputs/preview-repair-07/fresh-reuse.json)

追加的 32 条中，24 条脉宽 0.60、0.62、0.70 s 的输入均改善。#293 从 5.022835% 降至 4.843110%，#294 从 5.051641% 降至 4.859630%。两条均为 2.40 s 加载、种子 311301。8 条 2.40 s 长脉冲全部退步，平均值从 3.850081% 升至 3.889676%，仍逐条达标。[压力检查](design/preview-repair-07-stress.svg) · [修复轨迹](design/preview-repair-07-stress-pair.svg)

动作变化率的均值由 0.948541/s 升至 0.949593/s，最大值均为 1.738274/s。C34 短时最大截断率为 0，最大触界比例 8%，求解失败 0 拍，最大残差 5.331×10⁻⁹。120 s 恢复末 10 s 最大绝对偏差为 4.000152 mm，最大动作变化率 0.151871/s，最大触界比例 0.552301%，截断和求解失败均为 0，最大残差 3.093×10⁻⁹。长时恢复单独判定。[恢复图](design/preview-repair-07-recovery.svg) · [原始恢复数据](../outputs/preview-repair-07/long/results.json)

## 四条未通过工况

均为 −2 N、最大延迟 0.10 s、7.20 s 加载。外部阶跃在 0.50 s 到达 0.5 m，按 [0.50,12.00) 内 575 个采样区间计分。整窗平方误差积分限额为 7,187.5 mm²·s。内部偏置与位移预留都计入误差。

| 新输入 | 质量 / kg | 脉宽 / s | 噪声种子 | C29 → C34 | C34 超出积分限额 / mm²·s |
|---|---:|---:|---:|---:|---:|
| [#268](../outputs/preview-repair-07/challenge/preview-c34-066/trace.csv) | 0.5 | 0.60 | 311201 | 5.304805% → 5.066304% | 191.89 |
| [#280](../outputs/preview-repair-07/challenge/preview-c34-072/trace.csv) | 0.5 | 0.60 | 311202 | 5.221342% → 5.067535% | 195.48 |
| [#274](../outputs/preview-repair-07/fresh/preview-c29-274/trace.csv) | 1.8 | 0.60 | 311201 | 5.173834% → 5.173834% | 508.46 |
| [#275](../outputs/preview-repair-07/replay-275/trace.csv) | 1.8 | 2.40 | 311201 | 5.790526% → 5.790526% | 2,452.43 |

**轻质量。** #268、#280 的窗口在 7.82 s 开始，位置过冲分别从 106.77 降至 82.84 mm、从 97.18 降至 80.43 mm。二者的加载期间积分已达 5,472.75、5,457.72 mm²·s，撤载后仍消耗 1,488.27、1,523.90 mm²·s，另外还有起步和预留代价。两条都在 7.98 s 首次反向制动。仅提前判断脉冲结束的办法没有消除加载阶段的下探。[轻质量对照图](design/preview-repair-07-light.svg) · [#268 冻结回放](../outputs/preview-repair-07/replay-268/report.html) · [分段积分](../outputs/preview-repair-07/replay-segments.csv)

**重质量。** #274、#275 估计质量均为 1.8 kg，不触发新窗口。换种子 311202 的 #286、#287 分别为 4.463719%、4.562019%。#275 在撤载前就消耗了 9,499.46 mm²·s，撤载后仅增加 140.47 mm²·s。#274 在撤载后仍向下运动，并非简单的正向过冲。[重质量配对图](design/preview-repair-07-heavy.svg) · [#275 冻结回放](../outputs/preview-repair-07/replay-275/report.html) · [#275 观测器](../outputs/preview-repair-07/replay-275/observer.csv)

### 同一触界时刻，速度相差 79.34 mm/s

#275 和 #287 都在 7.46 s 达到 5 N。此时位置偏差分别为 −28.38、−26.12 mm，速度分别为 −352.81、−273.47 mm/s。7.20 至 7.32 s 之前到达的测量还不能反映这次加载。在这六拍内，两条实控力均值分别为 0.0405、2.4682 N。7.90 s 的位置偏差差值达到 −32.01 mm。

以 1.8 kg 真实模型离线重建，两次加载和初态相同，位置差由实控力差经线性系统传播产生。把实控力差按时间区间截取后分别推进，得到下表。所有分段之和与两条轨迹直接相减一致。固定了已记录动作，不能解释为单独改变某段动作后闭环就会获得相同收益。

| #275 减 #287 的动作区间 | 对 7.90 s 位置差的贡献 / mm |
|---|---:|
| 加载前 | +61.71 |
| 7.20 至 7.32 s，加载信号尚未到达 | −80.21 |
| 7.32 至 7.46 s，首个可能受影响的测量至触界 | −13.51 |
| 7.46 s 至 7.90 s | 约 0 |

![重质量动作时段分解](design/preview-repair-07-heavy-history.png)

[重建脚本](../scripts/diagnose_preview_width_heavy.py) · [逐拍速度、测量与贡献](../outputs/preview-repair-07/heavy-samples.csv) · [积分差分解](../outputs/preview-repair-07/heavy-cost-difference.csv)

## 固定动作历史的离线时间界限

固定第 k 拍之前的实控力，保留对象与该条真实扰动。将此后每拍的控制力只限制在 ±5 N，放宽动作变化率、观测和控制器结构。令 G 为零阶保持下控制力到位置的离散响应矩阵。对每个评分点 j，先将第 k 拍开始的力置零，得到中心位置 cⱼ。所有可达位置都在半径 5 Σᵢ≥ₖ |Gⱼᵢ| 的区间内。各点独立取外部参考到区间的最小距离，再算 NRMSE，得到乐观下界。解析阶跃响应与独立状态空间推进交叉核对。

| 工况 | 前一拍下界 | 下界首次超过 5% 的决策时刻 | 该拍下界 |
|---|---:|---:|---:|
| #275 | 4.995766% | **7.44 s** | **5.490326%** |
| #274 | 4.923980% | 7.46 s | 5.088569% |
| #280 | 4.982165% | 8.00 s | 5.011315% |
| #268 | 4.994286% | 8.06 s | 5.000468% |

下界超标说明保留此前动作时再补救已经来不及。#275 需要在 **7.42 s 或更早** 改变动作，#280 需要在 7.98 s 或更早改变动作。前一拍下界达标仍不保证有可行控制。各采样点的最佳动作未必能同时实现，真实质量和扰动也没有提供给线上控制器。结论仅适用于这些动作历史。

![固定此前动作的逐拍误差下界](design/preview-repair-07-history.png)

[下界脚本](../scripts/bound_preview_width_history.py) · [摘要](../outputs/preview-repair-07/history-bounds.csv) · [逐拍计算值](../outputs/preview-repair-07/history-bound-samples.csv)

## 从第六组 #268 到 C34

用第六组冻结配置重跑第六组 #268、同噪声长脉冲 #269 及第五组 #280，轨迹和观测器都与原记录逐字节一致。[复现清单](../outputs/preview-repair-07/reproduction.json) · [第六组研究总结](PREVIEW_REPAIR_06_RESULTS.md)

C34 继承 C29，仅在质量估计 ≤ 0.8 kg、固定延迟 5 拍时记录首次连续 10 拍估计扰动力 ≤ −1.25 N 的首拍 b。从 b+20 至 b+35 拍临时将脉宽系数 α 由 4 改为 −2，持续 45 拍证据触发的原先验切换有优先权。判定只用此前已完成的估计。质量由控制器估计，不输入真实脉冲参数。所有物理限制保持不变。

第六组 #268 的 C29 误差为 5.072536%。C34 在 8.00 s 的力估计由 −1.866 N 变成 −0.623 N，实控力由 +2.018 N 变成 −0.777 N。首次反向制动提前一拍，撤载后积分从 2,351.51 降到 1,705.23 mm²·s，过冲从 113.21 降到 95.03 mm，整窗降至 **4.845894%**。同噪声 #269 从 4.527436% 升到 4.532153%。第五组 #280、#281 的 C34 回归为 4.682542%、4.484857%。[旧反例对照图](design/preview-repair-07-paired.svg) · [诊断逐拍记录](../outputs/preview-repair-07/diagnosis-samples.csv) · [诊断分段积分](../outputs/preview-repair-07/diagnosis-segments.csv)

**固定历史后只换权重。** 第六组 #268 和 #269 在 7.92 s 之前的测量、估计和动作完全相同。在各自的 C34 测量和动作历史上重算，7.90 s 时 α 从 4 改为 −2 后，两条的“已结束”假设权重均从 0.55% 上升至 14.39%。到 8.00 s 时，短脉冲上该权重从 5.79% 上升至 68.56%，长脉冲上从 0.75% 上升至 16.14%。这是固定历史下的模型权重，未做概率校准。[重算代码](../scripts/analyze_preview_width_weights.py) · [原始权重](../outputs/preview-repair-07/fixed-history-weights.csv) · [权重对照图](design/preview-repair-07-weights.svg)

8 个候选都通过 10 条诊断，前三名为 C39、C35、C34。追加 22 条后，C35 与 C39 均在第六组 #185 的 2.40 s 持续负载上超标，分别为 5.497391%、5.488087%，C34 在该条为 4.614998%。只有 C34 通过 32/32。[筛选记录](../outputs/preview-repair-07/shortlist.json) · [候选选择](design/preview-repair-07-selection.svg) · [淘汰案例](design/preview-repair-07-screen.svg)

开发回归中 C29、C34 分别通过 1,715、1,716 条。平均 NRMSE 从 2.726327% 降至 2.719765%，最大从 5.072536% 降至 4.898484%。96 条改善、1,526 条持平、94 条退步。重新执行 198 条，32 条选拔记录的轨迹及观测器均逐字节复现。其余 1,518 条核对原始记录和首次触发前恒等性。[回归指标](../outputs/preview-repair-07/development-metrics.csv) · [复核证明](../outputs/preview-repair-07/regression-reuse.json) · [配对图](design/preview-repair-07-development.svg)

## 证据与复现

- [冻结记录](../outputs/preview-repair-07/frozen/selection.json) 的 SHA-256 为 `c66a2247ef32d7f469283b1aa3ead3cdbe80174320308f182b6a07604f87fb99`。冻结后才生成本轮 336 条新输入，完整输入指纹互异且与冻结前 4,932 条无重合。[验收后索引](../outputs/preview-repair-07/observed-after-validation.json) 共 5,268 条。下一轮开发回归可用 [1,716 条](../outputs/preview-repair-07/development-pairs.json) 和 [324 条](../outputs/preview-repair-07/fresh-pairs.json) 合计 2,040 条不同短时输入。
- 开发及验收共 [790 条实跑](../outputs/preview-repair-07/all-runs.csv)，六个阶段在 Python 3.9.13 环境复核，共 538,800 拍。最大物理差异 3.89×10⁻¹⁵，指标复算差异 0。抽查 7,110 次控制优化与 7,272 次后验估计。10 个诊断点的目标函数损失线性上界大于 10⁻⁷，保留首步二次项后，上界最大 3.33×10⁻⁹。该损失上界独立于原求解残差判据。[统计](../outputs/preview-repair-07/audit-totals.json) · [界限复查](../scripts/check_preview_width_gap.py)
- 10 次未通过的实跑包含筛选中淘汰的 2 次、验收基线 6 次及候选单独运行的 2 次。候选另外两条未通过的重质量工况沿用基线记录。按输入判定 C34 共 4 条失败。单独用冻结配置重新执行了 #268 与 #275，轨迹逐字节一致。#275 的观测器增加三个窗口字段，所有共有字段一致。
- [控制器](../scripts/preview_width_window_mpc.py) · [开发选拔](../scripts/study_preview_width_window.py) · [冻结与验收](../scripts/advance_preview_width_window.py) · [物理与后验复算](../scripts/audit_preview_width_window.py) · [分支证明](../scripts/audit_preview_width_reuse.py) · [专项测试](../scripts/test_preview_width_window.py)。32 项专项测试通过。复核完成和性能达标分别记录为 `checks_passed` 与 `performance_passed`。

在项目根目录从 PowerShell 执行以下命令。每次回放单独创建目录，不计入验收。省略 `--case` 会回放第六组旧 #268。

```powershell
$env:PYTHONPATH = "$PWD/src;$PWD/outputs/science-deps;$PWD/outputs/chart-deps;$PWD/outputs/qp-deps;$PWD/scripts"
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
$env:PYTHONUTF8 = "1"
$py = "$env:USERPROFILE/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe"
$root = "outputs/preview-repair-07"
foreach ($i in 275,274,268,280) {
    & $py scripts/run_preview_010.py --profile "$root/frozen/research-replay-only.json" --case "$root/fresh/preview-c29-$i/config.json"
}
& $py -m unittest test_preview_width_window test_preview_release test_preview_onset_reserve test_preview_repair test_preview_research
```

## 下一轮优先级

先复现 #275、#287，检查预留期间的速度估计、噪声引起的执行力下降和延迟窗口内的控制余量。再对照 #274、#286 和轻质量 #268、#280，区分加载下探与撤载后的过冲。下一组可预登记比较重质量动作平滑、早期负载证据与轻质量制动的独立贡献，保留正向、无载和长脉冲的代价。禁止把反例时刻或噪声种子编入控制器。

本组全部为有限合成仿真，含共享噪声，不能推断总体通过率、连续域稳定性或实物性能。验收后未继续调参，第八组尚未启动。
