# 第四轮方案的补充噪声压力测试

冻结方案在96条补充仿真中通过93条。3条超过5% NRMSE，最坏5.279773%。96条都满足动作变化率、请求截断比例和数值求解门槛，最大动作变化率为1.599710/s。测试沿用0.10秒测量延迟、5 N限幅、原参考及0.5–12秒评价窗口。

| 对象质量 | −2 N脉冲起点 | 持续时间 | 噪声种子 | NRMSE | 原始轨迹 |
|---:|---:|---:|---:|---:|---|
| 1.8 kg | 7.8 s | 2.4 s | 271108 | 5.279773% | [CSV](../outputs/preview-r4-margin-noise-01/preview-c0-091/trace.csv) |
| 0.5 kg | 7.8 s | 0.6 s | 271106 | 5.079149% | [CSV](../outputs/preview-r4-margin-noise-01/preview-c0-062/trace.csv) |
| 1.8 kg | 7.8 s | 2.4 s | 271105 | 5.077070% | [CSV](../outputs/preview-r4-margin-noise-01/preview-c0-055/trace.csv) |

最坏工况在负载到来后，输出最低约0.406 m，期望为0.500 m。该轨迹的平方误差约60.4%出现在扰动期间，37.99%出现在扰动之前。轻对象的短脉冲超标中，约29.9%的平方误差出现在扰动结束后。这两种表现对应不同改进点，重对象要同时核对起步跟踪和负载到来后的控制余量，轻对象要核对脉冲结束后的恢复。

独立环境复算了96条轨迹的物理状态、测量噪声、指标及抽样求解，结果一致。12种物理工况共用8条噪声序列，结果用于定位薄弱工况。第四轮原172个输入的验收证据可在历史报告复现，整体结论需同时报告补测中的超标。

[补测报告及两组PNG/SVG](../outputs/preview-r4-margin-noise-01/report.html) · [独立复算记录](../outputs/preview-r4-margin-noise-01/independent-raw-audit.json) · [补测方案](PREVIEW_R4_MARGIN_PROTOCOL.md) · [第四轮历史验收](PREVIEW_TENTH_SECOND_RESULTS.md)
