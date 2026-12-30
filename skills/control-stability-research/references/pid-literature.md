# PID论文：原文、阅读范围与本项目采用的部分

本页P1–P7检索和核对：2026-11-01。后续P8起见[进阶论文记录](pid-robustness-literature.md)，不重复计数。本页原有阅读等级保持不变。以下为定向选读，非完整/最新系统综述。正文是独立归纳；不随skill传播论文PDF、全文或逐页翻译。摘要可得不代表定理和参数表已核对。

## P1 — Araki、Taguchi，2003（关键正文已核对）

**Two-Degree-of-Freedom PID Controllers**，International Journal of Control, Automation, and Systems 1(4)，401–411。

[高校原文存档](https://skoge.folk.ntnu.no/puublications_others/2003-araki-2dof-control.pdf)；核对§3–6，尤其式7–9、组件分离框图、§6.1的分步整定和适用限制。采用参考与反馈通道分别设计的结构；项目记号`b,c`分别对应文中`1-alpha,1-beta`。原文的理想检测器、相同扰动通道及近理想微分示例不能作为本项目含延迟、噪声和限幅的数值保证；不照搬表格增益。

## P2 — Rundqwist，1990（扫描原文关键页已核对）

**Anti-Reset Windup for PID Controllers**，Lund技术报告TFRT-7461；另见同题IFAC论文DOI `10.1016/S1474-6670(17)51865-0`。

[大学原文](https://lup.lub.lu.se/search/files/11244316/rund90t.pdf)。核对印刷页1–4，特别是页2的`M(u-v)`、跟踪时间常数及页3对条件积分和稳定假设的区分。采用积分器回算这一结构；数字更新是项目自行明确的离散实现。原文双水箱算例及连续时间条件不为本项目提供通用饱和稳定性证书。

## P3 — Romero Segovia、Hägglund、Åström，2014（关键正文已核对）

**Design of Measurement Noise Filters for PID Control**，19th IFAC World Congress，8359–8364。

[会议原文](https://skoge.folk.ntnu.no/prost/proceedings/ifac2014/media/files/1486.pdf)。核对§2及§2.1，式3–14。采用从完整闭环噪声到控制动作通道衡量噪声、联合考虑滤波与性能的原则。本项目计算离散采样白噪声协方差，并推导动作增量指标；不是把文中连续白噪声PSD公式直接当作离散方差。论文二阶测量滤波器也不等于原软件的一阶微分滤波器。

## P4 — Garpinger、Hägglund、Åström，2012（关键正文已核对）

**Criteria and Trade-offs in PID Design**，2nd IFAC Conference on Advances in PID Control，47–52。

[大学原文](https://lup.lub.lu.se/record/2437927/file/3917372.pdf)。核对§1–3关于IAE、最大灵敏度、噪声和整定取舍。采用显式约束、多目标与取舍图。`IE=1/ki`与IAE的关系有稳定、输入与过程等条件；不把它用于含饱和、有限脉冲任务的误差预测。

## P5 — Garpinger、Hägglund、Åström，2014（出版摘要和方法预览已核对）

**Performance and robustness trade-offs in PID control**，Journal of Process Control 24(5)，568–577，DOI `10.1016/j.jprocont.2014.02.020`。

[大学出版记录](https://lup.lub.lu.se/search/publication/19f1dbd1-070d-44c8-8ea1-24f711ea1645) · [出版页](https://www.sciencedirect.com/science/article/pii/S0959152414000730)。支持分别处理负载、参考、模型误差和噪声；完整期刊正文未获取，不声称复现其最优参数化算法。

## P6 — Hägglund、Åström，2004（摘要/出版信息已核对）

**Revisiting the Ziegler–Nichols step response method for PID control**，Journal of Process Control 14(6)，635–650，DOI `10.1016/j.jprocont.2004.01.002`。

[大学记录](https://lup.lub.lu.se/search/publication/3558483a-4e6c-4cb2-9862-0185d19a11ba)。摘要明确针对基本单调的阶跃响应。当前欠阻尼二阶对象不直接套AMIGO/ZN参数表；完整正文未获取。

## P7 — Skogestad，2003及作者后续说明（摘要/作者说明摘录已核对）

**Simple analytic rules for model reduction and PID controller tuning**，Journal of Process Control 13(4)，291–309，DOI `10.1016/S0959-1524(02)00062-8`。

[出版页](https://www.sciencedirect.com/science/article/pii/S0959152402000628) · [作者扩充版本/说明](https://skoge.folk.ntnu.no/publications/2003/tuningPID/mic-version/mic.pdf)。只核对摘要与作者关于振荡对象、ideal/series转换的说明；作者PDF文字提取受限，未将其标为全文已读。用于排除不恰当的实时间常数/串联PID直接套用，当前不实现其整定公式。

上述方法属于已有PID技术。本项目只能声称结构实现、针对特定模型的工程改进和可复现检验，不能将组合已有结构直接命名为原创控制理论。
