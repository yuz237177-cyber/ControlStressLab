---
name: control-stability-research
description: Research, design, and audit stability of sampled-data feedback control with delays, uncertainty, actuator saturation, and anti-windup. Use for PID robustness, slow decay, delayed oscillation, Lyapunov or LMI certificates, and checking whether simulations justify stability claims. Applies to control-system stability, not software reliability or generic prediction accuracy.
---

# 采样控制稳定性研究

把用户的稳定性目标转成明确的模型、检查条件和可审计证据。性能达标数量与稳定性分别报告；不能用前者替代后者。改进控制器、运行新的研究或发布软件，仍以当前用户授权范围为准。

## 先确定所谈的“稳定”

读取实际控制循环、配置和历史结果，明确：固定参数还是随时间变化；固定采样还是抖动；测量延迟还是执行延迟；整数拍还是分数拍；限幅、速率限制和抗饱和更新顺序。控制器只能使用实现中真正可用的信息。

按任务读取：

- 查论文与核对适用条件：[文献记录](references/literature.md)。区分原文关键章节已核对、摘要已核对、未能获取原文；不声称复现未读定理。
- 改进PID、双自由度参考通道、噪声动作或回算抗饱和：先读[PID设计与数字实现](references/pid-design.md)，按[PID论文阅读记录](references/pid-literature.md)核对结构和适用条件。保留持续负载检查，不能仅通过关闭积分消除慢模态。
- PID仍有误差越限，或要增加鲁棒约束、采样/延迟分析、执行器限制：读[鲁棒PID设计决策](references/pid-robust-design.md)与[进阶论文记录](references/pid-robustness-literature.md)。先定位通道与实现差异，再选整定或结构方法；这些论文不构成当前程序已有的证书。
- 极点、衰减、公共Lyapunov函数、时变延迟：[离散与延迟分析](references/discrete-and-delay.md)。
- 饱和、前馈、扰动与冻结检查：[非线性及验证](references/saturation-and-validation.md)。
- 当前工作区是ControlStressLab时：[项目衔接](references/controlstresslab.md)。不要把该项目的数值范围推广到其他设备。

## 核心判断规则

1. 建立与代码一致的完整内部实现，包括积分器、测量微分及滤波、延迟队列、保持器和抗饱和状态。核对单步推进与小信号轨迹，保留隐藏模态；不靠传递函数约消来证明内部稳定。
2. 固定线性模型先报告谱半径、数值残差及衰减率`alpha=-log(rho)/dt`。机器误差容限不是工程稳定裕量。目标衰减率由实际恢复要求事先声明，不能自动把`rho<1-1e-8`叫作稳定性足够强。
3. 稳定极点可能伴随瞬态放大。状态尺度明确后，可检查有限时域矩阵幂增益或Lyapunov界；有限时域最大值仅是观测值，不能当作全时域上界。
4. 先满足明确的稳定性/衰减约束，再比较误差、饱和和动作代价。无合格候选时返回“未找到”，保留原基线和原因；不静默放宽域、阈值或筛选条件。
5. 多个固定模型各自稳定，不推出时变参数或任意切换稳定。只有模型族、共同状态坐标及变化规则与证书对应，才使用公共Lyapunov、驻留时间、Lyapunov–Krasovskii或looped-functional结论。
6. 物理参数角点经矩阵指数映射后，通常不能直接当作离散矩阵凸包顶点。若缺少严格包络或适用定理，连续域结论保持“未证明”；增加网格只能增强数值证据。
7. 未饱和线性稳定、条件积分、动态抗饱和的区域稳定是不同问题。论文设计的动态补偿器证书不能套给现成的积分冻结逻辑。
8. 外加参考前馈不改变对应未饱和线性反馈的内部矩阵，但能改变参考激励、平衡点、输入余量及饱和行为。前馈改善跟踪，不自动增加反馈稳定裕量。
9. 优化器返回值、频率网格最大值和已证明的全频上界分别标注；局部驻点可能漏峰。双自由度结构中参考到输出通常不等于环路互补灵敏度T。先验证内部稳定，再讨论灵敏度指标。

## 研究或改进时的执行方式

先保存问题与假设：要求恢复多快、允许哪些初始状态/输入/参数变化、需要何种证据。根据问题选择最简单适用的方法，不默认要求每次都上LMI，也不把缺少证书当作已证明不稳定。

论文方法先核对信号位置、状态可获得性、连续/离散实现、采样和延迟假设、输入能量界及初始域。固定PID结构的联合增益与Lyapunov搜索可能是非凸问题，不能直接套用任意状态反馈的凸化结果。使用求解器时保留版本、状态、证书矩阵与独立残差；求解器的“optimal”字样不是证书本身。

按已声明范围挑战候选：自由衰减、非零初态、扰动移除后的恢复、饱和退出与再次进入、参考变化、参数失配；有抖动/时变延迟需求才增加对应模型。持续非零扰动下应检查相应有界性/增益，不要求所有状态回到零。看过的验证数据转为开发数据，下一轮使用新的冻结检查。

输出需说明：候选是否满足哪一层稳定性条件、最差位置和衰减速度、误差等性能取舍、仍失败的情形、结论覆盖范围及保存的原始依据。仿真未发散、较少越限、有限网格通过、线性矩阵证书与非线性区域证书不互相替代。

## 可运行工具

`scripts/audit_discrete.py`审计已经给定的自主离散闭环矩阵。它不搜索控制器、不建立饱和证书，也不证明矩阵族覆盖真实对象：

```sh
python scripts/audit_discrete.py --input model.json --output audit.json --steps 256
python scripts/audit_discrete.py --input family.json --alpha 0.2 --output audit.json
python scripts/selfcheck.py
python scripts/pid_noise_audit.py --input model.json --output noise.json --noise-std 0.005 --input-limit 5
```

脚本路径相对本skill目录；需要NumPy和SciPy。具体输入、状态尺度和证书含义见[离散与延迟分析](references/discrete-and-delay.md)。输出文件已存在时拒绝覆盖。

`pid_noise_audit.py`对给定离散模型计算未饱和平稳白噪声下的动作和动作增量方差；是PID噪声筛选工具，不能替代带参考、扰动和饱和的实际动作变化率验收。运行`python scripts/pid_noise_selfcheck.py`核对解析例子。
