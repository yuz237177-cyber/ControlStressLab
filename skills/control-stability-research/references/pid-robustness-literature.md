# PID进阶论文：鲁棒整定、实现与执行器

检索核对日期：2026-11-02。承接[首轮P1–P7](pid-literature.md)。本页是针对已有失败问题的定向选读，不是最新/完整综述。每项区分读到的原文、可借鉴的做法和迁移缺口；原文定理未在项目中实现。只保存书目信息与独立笔记，不分发论文PDF。

## P8 — Cammann、Jäschke，2024：鲁棒约束与漏峰

**Robust PID controller tuning using bilevel optimization**，IFAC-PapersOnLine 58(7)，316–321，DOI [10.1016/j.ifacol.2024.08.081](https://doi.org/10.1016/j.ifacol.2024.08.081)。[会议预印本](https://skoge.folk.ntnu.no/prost/proceedings/PID-2024/0056.pdf)。出版页信息与会议预印本页码382–387分开记录。

**关键正文已核对**：§2.2、§3.1/3.3、§4.1、§5.1；式13–14与Algorithm 1。把性能整定与S/T峰值约束结合；作者明确局部极值可能漏掉更高峰，算例也公开了小幅约束违反。

**采用**：候选生成与独立峰值复查分开；同时保留误差和约束残差。**不直接迁移**：KKT条件不保证全局峰值或全局最优；HIE代理不等于本项目有限时域NRMSE。原文连续频域及滤波定义需映射到实际离散实现，当前没有复现其双层优化器，也不借用文中运行时间。

## P9 — Alfaro、Vilanova，2022：相同增益，不同实现

**PID control: Resilience with respect to controller implementation**，Frontiers in Control Engineering 3，1061830，DOI [10.3389/fcteg.2022.1061830](https://doi.org/10.3389/fcteg.2022.1061830)。[出版全文](https://www.frontiersin.org/journals/control-engineering/articles/10.3389/fcteg.2022.1061830/full)。

**关键正文已核对**：§2–4、§5.2–5.3及§6；PDF第3–5页式2–19和Table 1。比较PI-D、I-PD与双自由度参考处理，在反馈相同的线性模型中跟踪表现仍可不同。

**采用**：导入参数须同时保存控制方程、微分/滤波位置和权重；跟踪、抗扰、动作分项对照。**不直接迁移**：其SRT模型是实时间常数构成的一阶/过阻尼二阶加纯滞后，不能给欠阻尼对象照抄整定表；无饱和下反馈相同的结论不能直接扩展到参考踢动触发限幅后的轨迹。文中性能损失分类阈值不作为通用验收标准。

## P10 — Selivanov、Fridman，2018：二阶PID的采样实现

**Sampled-Data Implementation of Derivative-Dependent Control Using Artificial Delays**，IEEE Transactions on Automatic Control 63(10)，3594–3600，DOI [10.1109/TAC.2018.2797186](https://doi.org/10.1109/TAC.2018.2797186)。[作者预印本](https://arxiv.org/pdf/1801.05696) · [大学录用稿及出版信息](https://eprints.whiterose.ac.uk/153386/1/StabDelayPID.pdf)。

**关键正文已核对**：§III，式16–19、Theorem 3、Remark 6及二阶算例。针对二阶对象，使用过去采样值矩形积分与`(y[k]-y[k-q])/(q*h)`差分；给定连续控制器指数稳定后，研究足够快采样下保持衰减的条件。

**采用**：积分时序、微分历史间隔和采样周期必须一起映射。**不直接迁移**：人工差分间隔`q*h`不是传感器延迟；现有指数微分滤波、测量队列和抗饱和均未被该定理直接覆盖。没有实施其LMI，不能从“足够快”推定本机0.02s已获得证书。

## P11 — Cervin等，2004：固定延迟与时变抖动

Anton Cervin、Bo Lincoln、Johan Eker、Karl-Erik Årzén、Giorgio Buttazzo，**The Jitter Margin and Its Application in the Design of Real-Time Control Systems**，RTCSA 2004。[高校作者原文](https://retis.santannapisa.it/~giorgio/paps/2004/rtcsa04.pdf) · [Lund出版记录](https://lup.lub.lu.se/search/publication/536017)。未确认DOI，不补猜测编号。

**关键正文已核对**：§2.1–2.3，Figure 1、Theorem 1、Definitions 1–4、Remark 2及PID算例。模型是无抖动周期采样、线性数字控制器、ZOH后变化的执行延迟，拆为`L+[0,J]`；充分条件产生抖动裕量下界。

**采用**：分别报告延迟位置、最小值和变化幅度。**不直接迁移**：当前测量队列不是该执行延迟模型；混叠项与全频条件不能由少量频点替代。其线性结论不覆盖限幅；固定延迟均稳定也不构成时变延迟保证。

## P12 — Galeani、Onori、Teel、Zaccarian，2008：幅值与速率共同限制

**A magnitude and rate saturation model and its use in the solution of a static anti-windup problem**，Systems & Control Letters 57(1)，1–9，DOI [10.1016/j.sysconle.2007.06.011](https://doi.org/10.1016/j.sysconle.2007.06.011)。[作者机构全文](https://pangea.stanford.edu/ERE/pdf/OnoriPDF/Journals/1.pdf)。期刊年2008，在线发表于2007，二者分开。

**关键正文已核对**：§2式3、Remark 1、Lemma 1，§3式7–11、Assumption 1与Problems 1–2，§5 Theorems 1–2。执行器具有内部记忆，限幅与限速组合的顺序影响响应；文中抗饱和结构有特定区域稳定条件。

**采用**：动作变化率指标与硬速率饱和分开建模，保留请求、实际动作及执行器状态。**不直接迁移**：要求连续时间严格真有理控制器、未约束闭环适定且内部稳定；当前带比例直通和数字更新的PID不满足原结构。简单逐拍裁剪增量不等于复现该执行器模型或证明。未实施其LMI。

## P13 — Zaccarian、Teel，2005：切换后轨迹而非只看第一拍

**The L2 (l2) bumpless transfer problem for linear plants: its definition and solution**，Automatica 41(7)，1273–1280，DOI [10.1016/j.automatica.2005.02.003](https://doi.org/10.1016/j.automatica.2005.02.003)。[作者预印本](https://homepages.laas.fr/lzaccari/preprints/ZackAuto05.pdf)。

**关键正文已核对**：§2 Assumption 1、Definitions 1–2与Problems 1–2，§3式8、Theorem 1、离散式12、饱和条件16/Theorem 2及§3.1初始化。给出连续/离散时间下相对于目标响应的切换后偏差评价与补偿设计。

**采用**：若有在线切换需求，同时检查状态初始化、动作跳变和后续输出轨迹。**不直接迁移**：输出瞬间相等或按`I=u_old-P-D-FF`重置不等于实现论文；其模型补偿器、BIBD（有界输入有界差）假设及饱和可跟踪条件仍须满足。有限预运行不等于已建立理想历史；单次无扰切换也不等于任意反复切换稳定性。当前没有新增切换功能。

## 如何使用本页

按[设计决策](pid-robust-design.md)选择适用方法；保留已有论文阅读级别，不能因为后来读到引用它的论文就把原文升级为已核对。全文可访问也不表示逐页精读或完成定理复现。
