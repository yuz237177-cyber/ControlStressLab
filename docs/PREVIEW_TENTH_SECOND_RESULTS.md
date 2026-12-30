# 二阶抗扰 5% 仿真验收结果

冻结方案在完整开发集通过596/596，在第4批全新输入通过172/172，另通过12/12条120秒恢复测试。最新验收的最坏NRMSE为4.992039%，动作变化率最大1.587777/s。最大测量延迟0.10秒，限幅5 N，按原外部参考和0.5–12秒窗口逐工况评分。

先前各批输入的通过数分别为170/172、168/172和171/172。这些失利记录都已保留，进入后续开发。最新一批输入在候选冻结后生成，与此前观察过的输入逐条核对哈希。原PID基线使用相同输入复现并保留。

选中方案使用4 mm内部参考偏置，计算误差时仍使用外部参考。启动质量估计来自此前的测量和执行输入，脉冲估计仅使用已经到达的测量。结论适用于这些预声明的合成仿真工况，硬件性能和全连续域稳定性尚待研究。

[验收报告和图表](../outputs/preview-tenth-second-2026-11-03/report/report.html) · [冻结记录](../outputs/preview-tenth-second-2026-11-03/frozen-r4/selection.json) · [独立复核与结论](../outputs/preview-tenth-second-2026-11-03/frozen-r4/validation-receipt.json) · [可运行研究预设](../configs/research-preview-010.json) · [确定性回放](../outputs/preview-tenth-second-2026-11-03/frozen-r4/integration-replay/report.html)
