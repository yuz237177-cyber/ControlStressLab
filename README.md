# ControlStressLab

[![tests](https://github.com/yuz237177-cyber/ControlStressLab/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/yuz237177-cyber/ControlStressLab/actions/workflows/tests.yml)
[![version](https://img.shields.io/badge/source-1.1.2-green)](docs/PID_PAPERS_RESULTS.md)

**面向单输入单输出系统的控制器压力测试、参数整定与性能分析桌面工具。**

## 当前研究 · 零点与漂移实验台

**测量偏了 2 mm，是传感器偏了，还是夹具放错了？** 在离线实验台切换“真实零偏”和“零位放错”。两例使用逐点相同的静止读数，只有动态日志不同。页面内置 8 个示例，也支持导入三份 CSV 在本地复算。

[下载离线实验台（HTML）](https://github.com/yuz237177-cyber/ControlStressLab/raw/refs/heads/main/examples/log-zero.html) · [报告和反例](docs/LOG_ZERO_06_RESULTS.md) · [逐条数据](reports/log-zero-06/) · [复现实验](diagnosis/README.md)

Windows 源码目录可直接双击 [Start-Log-Zero.cmd](Start-Log-Zero.cmd)。相关噪声下，同样追加 24 秒采样，已知零位的静止方案比动态复测多判对 113 个恒定零偏，少判对 84 个负载变化。两种噪声合计，夹具若偏离 2 mm，静止方案会误报 458/480 个正常任务。结果来自合成仿真，仅用于离线研究。

![相关噪声下的采样代价和诊断效果](docs/design/log-zero-06-cost.png)

## 微小变化复测台

**第一次没报警，哪些记录值得再测？** 对比两份闭环日志，估计相邻采样之间的噪声相关性。只有当分数接近报警线时才建议追加一对记录。可以用六组仿真示例，也可导入自己的四列 CSV，文件留在浏览器本地。

[下载离线复测台（HTML）](https://github.com/yuz237177-cyber/ControlStressLab/raw/refs/heads/main/examples/log-weak.html) · [实验结果和反例](docs/LOG_WEAK_05_RESULTS.md) · [逐条数据](reports/log-weak-05/) · [复现方法](diagnosis/README.md)

下载后用浏览器打开，或在 Windows 源码目录双击 [Start-Log-Weak.cmd](Start-Log-Weak.cmd)。在默认示例 #203 点“加入复测日志”，观察负载变化如何被检出。切换到 #111 可看到复测引入的误报。

在 1,440 个合成诊断任务中，选择复测 545 次，判对 **685/960 个微小变化**。全部未报警都复测需要 874 次，判对 687 个。正常误报为白噪声 3/240、相关噪声 2/240。相关噪声下的 2 mm 零偏仅判对 51/240。

![同一批仿真日志的追加复测成本和效果](docs/design/log-weak-05-budget.png)

## 闭环日志故障诊断

**响应偏了，是测量时间错了一拍，还是摩擦增大？** 用两份闭环日志分别拟合两种解释，比较哪个更符合测量。只需要时间、参考、到达测量、实控力四列数据和申报的测量延迟。

在申报 5 拍延迟的补测中，分别估计质量后，时延与摩擦判对数从 **391/480 提高到 480/480**。另外一批申报 1–4 拍的实验只多判对 1 对。5 拍补测仍漏掉 11 对微小零偏和 5 对微小负载变化。这些结果来自单项变化的合成仿真。

[下载交互诊断页（HTML）](https://github.com/yuz237177-cyber/ControlStressLab/raw/refs/heads/main/examples/log-diagnosis.html) · [研究结果和反例](docs/LOG_DIAGNOSIS_04_RESULTS.md) · [逐条数据](reports/log-diagnosis-04/) · [复现实验](diagnosis/)

用浏览器打开下载的页面，点击混淆矩阵里的数字，可以查看主实验 2,160 对日志的判定和残差。两批补测另附逐条数据。

![5 拍延迟补测](docs/design/log-diagnosis-04-edge.png)

## 闭环日志实验室

**换控制器以后，原来的日志还能用来做什么？** 导入时间、参考、到达测量和实控力四列数据，选择已知延迟，即可离线预测另一种控制器的响应。有复验日志时，还能检查两次实验的工况是否可能相同、分解模型与反馈造成的偏差。

**[下载闭环日志实验室和示例数据（ZIP，3.3 MB）](https://github.com/yuz237177-cyber/ControlStressLab/raw/refs/heads/main/reports/ControlStressLab-demo.zip)**

解压后用浏览器打开 `log-replay.html`，无需安装 Python。先点“反馈放大”和“反向替换”，再试“同负载误报”。已下载源码的 Windows 用户可直接双击 [Start-Log-Replay.cmd](Start-Log-Replay.cmd)。[单文件演示](examples/log-replay.html)

| 新增研究问题 | 有限仿真结果 |
|---|---|
| 两份日志可能来自相同工况吗？ | 不读真实质量和负载。负载不变时误报 1/240，变化 0.02 N 时检出 204/240，变化 0.10、0.50 N 时各检出 240/240。 |
| 能预测换控制器后的测量吗？ | 同噪声 240 条新输入、六方向共 1,440 对。预测误差中位数 0.242 mm，最大 89.613 mm。 |
| 只能复验两成时先看哪些？ | 闭环敏感度排序找到最差一成中的 106/144 对，仍漏掉 38 对。 |
| 换噪声时怎样验证预测？ | 每个目标复验六次。六个方向的组均值校正后都更接近另外四次的参照，单条仍有波动。 |

[实验、反例和推导](docs/LOG_REPLAY_RESULTS.md) · [复现说明](innovation/README.md) · [路线图](docs/ROADMAP.md)

[公开演示包](reports/README.md)包含示例日志、五幅图和九份结果表。研究文档中指向 `outputs/` 的链接需要本机完整实验归档。

![用两份实控力日志诊断反馈如何改变预测误差](docs/design/log-replay-01-feedback.png)

## 历史控制器研究

以下是 v1.1 的抗扰与稳定性研究记录，沿用[当时的验收标准](docs/V1_1_ACCURACY_STABILITY_GOALS.md)。当前优先扩展实验方法，暂不追求逐工况 5%。日志重演精度与跟踪精度分别报告。桌面默认控制器保持原样。最近的控制器实验见[第十组筛查](docs/PREVIEW_RESPONSE_10_RESULTS.md)。

**二阶抗扰研究进展（2026-12-14）**　C22 通过 1,132/1,132 条开发回归，冻结后在 292 条全新输入中通过 290 条，仍有两条 NRMSE 超过 5%。同输入对照 C20 通过 288 条。C22 平均误差从 2.9232% 降到 2.9005%，最坏误差从 5.3840% 升至 5.5613%。12 条 120 秒恢复均通过。研究候选保留用于复盘，桌面默认控制器保持原样。[实验、图表与两条反例](docs/PREVIEW_REPAIR_RESULTS.md) · [冻结前协议](docs/PREVIEW_REPAIR_05_PROTOCOL.md)

**此前 R4 的有限仿真结果**　在最大 0.10 秒的固定测量延迟、5 N 限幅和原 0.5–12 秒窗口下，R4 通过当时的 172/172 个新工况，最坏 NRMSE 为 4.992039%，最大动作变化率为 1.587777/s。12 条 120 秒恢复均通过，最后 10 秒最大偏差约 4.00 mm。控制器使用参考预见和已到达的测量。后续补测发现了新的反例。[目标与信息约束](docs/FIVE_PERCENT_TARGET.json) · [第四批冻结验收协议](docs/PREVIEW_TENTH_FRESH_R4_PROTOCOL.md)

前三批冻结验收分别通过170/172、168/172和171/172，失败轨迹均已保存。第四批方案保留多种脉冲时长假设，减少持续负载被过早判定结束的情况。内部参考偏置为4 mm，计算误差时使用外部参考。[阶段结果、图表和复核](docs/PREVIEW_TENTH_SECOND_CHECKPOINT.md)

双击 `Start-Preview-010-Research.cmd` 可在本机回放 R4 研究工况并导出轨迹与图片。[R4 验收报告与复现说明](docs/PREVIEW_TENTH_SECOND_RESULTS.md)

**补充噪声压力测试通过93/96。** 0.10秒延迟处有3条晚期负向扰动超过5%，最坏NRMSE为5.279773%。三条都满足动作门槛。[补测协议、反例和原始轨迹](docs/PREVIEW_R4_MARGIN_RESULTS.md)

**历史0.20秒研究检查点**：六阶段及能力诊断共386次执行、385条完整轨迹经独立复算；0.20s／5N最小候选最坏误差约6.537%，4/8开发边界同时通过。当时0.10s／5N的8/8只是开发诊断，后续新域的严格检查另行记录，不能替代或改写旧域结论。[旧域结果、图片与限制](docs/FIVE_PERCENT_RESEARCH_RESULTS.md)

**当前推荐：固定名义模型协调（2026-11-03）**。90项候选、5208次研究仿真及独立审计后，冻结方案只将名义质量0.5→0.65kg。同一批全新输入的误差越限43→37，修复6项、无新增超标；有限80点最慢衰减提高约27%，最坏初值恢复21.30→14.62s、大脉冲35.40→21.02s。20条输入的误差数值上升，平均动作与饱和有所增加，全部保留。[参数、取舍与原始依据](docs/NOMINAL_FEEDBACK_RESULTS.md)

双击`Start-SecondOrder-Nominal.cmd`运行当前源码研究预设，需要Python及桌面依赖；原联合入口和便携程序继续保留。新输入中的43→37不能与上轮不同种子的49→46直接相减。

![固定名义模型协调的新输入验收](docs/design/nominal-feedback-fresh-overview.png)

**滤波延迟预测研究补充**：新增可选研究分支，272项测试通过；48组新参数均在1.8kg、0.3s测量延迟处未通过完整内部稳定性筛选，未替换当前联合方案。独立诊断也未支持直接使用当前观测速度替代位置微分。保存6组PNG/SVG及失败矩阵；基线归档重名问题已修复并重跑400条唯一轨迹，原异常批次保留，总执行800次。本轮没有新增误差改善或新种子验证。[结果、修复记录与证据](docs/FILTERED_PREDICTOR_RESULTS.md)

**联合设计补充（2026-11-02）**：两轮6396次研究仿真后，最终参考D权重0.5→1通过独立复算与全新输入验收。同一批新工况中域内误差越限31/128→28/128、边界18/32不变，总计49→46；平均误差下降，修复4项、新增1项退步。有限网格衰减及最坏长时恢复保持原水平，动作和短时饱和占比略升。保存10组PNG/SVG、首轮否定结果和全部轨迹。[完整结果与限制](docs/PID_OBSERVER_JOINT_RESULTS.md)

双击`Start-SecondOrder-Joint.cmd`可打开上一阶段的联合研究预设，需要Python与桌面依赖。它使用当前源码；原配置、旧入口和旧便携包保留。

![联合设计新输入验收](docs/design/pid-observer-joint-fresh-overview.png)

从定义对象、声明要求，到多工况搜索、冻结主选和新工况验证，保留每项结论对应的配置、模型、原始轨迹与图表。项目按动力学类型组织，不绑定电机或轨道交通。

> 全部示例与公开实验来自合成仿真，尚未进行硬件验证。有限工况下满足要求、正裕度或可复现，均不构成真实设备适用性或鲁棒稳定性证明。

## 二阶误差改善补充：延迟预测与扰动观测PID

使用已有稳定性skill，按DOB-PID、LADRC、超前滞后PID顺序比较，保留三个初步未通过的结果；另立协议联合整定外层PID与观测器。冻结候选在同一批160个新输入上：域内误差越限53/128→35/128、边界25/32→18/32，动作变化率下降，饱和/动作越限均为0。修复27个输入、另有2个退步，仍有53项误差未达标。

7656次新增研究仿真经独立复算，267项回归测试及源码GUI真实后台任务检查通过；保存13组PNG/SVG。控制器仅使用延迟测量、已知固定延迟、名义模型和历史实际输入，有限网格通过不构成全域或硬件稳定性证明。[方法、参数、否定结果与限制](docs/COMPENSATION_RESULTS.md)

本机双击`Start-SecondOrder-Observer.cmd`打开**源码研究预设**，需要Python与桌面依赖。本轮尚未打包新的独立桌面版，未新增GitHub Release。旧PID与旧便携版继续保留。

![延迟预测与扰动观测结果](docs/design/compensation-final-overview.png)

**剩余误差定位补充（2026-11-02）**：在当前预测观测PID上新增800次配对诊断，确认脉冲抗扰、固定测量延迟与模型失配是优先方向。移除脉冲后域内35项越限降到0，但这是改变测试任务的诊断，不是新控制器收益；当前参数保留。保存12组PNG/SVG、全部轨迹及独立复算。[定位结果与后续设计](docs/OBSERVER_RESIDUAL_RESULTS.md)

**固定外层PID的首轮补偿整定**：32组观测参数、720次开发；11组Schur有限模型合格，3组含基线达到当前衰减要求，两个新方案均未通过误差门槛。保留原参数、6组PNG/SVG和全部否定结果。[多目标取舍与结果](docs/PULSE_COMPENSATION_RESULTS.md)

## v1.1.2：文献驱动的双自由度PID改进

先核对7篇PID相关文献并更新[稳定性skill](skills/control-stability-research/SKILL.md)，再实现参考微分加权、可选回算抗饱和与完整闭环噪声筛选。胜出方案保留积分，采用双自由度参考整形和原条件积分。

与第三轮常用方案在同一批新输入上比较：域内越限57/128→55/128，边界仍25/32；大脉冲最坏恢复58.12→36.86s，初值最坏恢复39.12→29.80s；有限网格最慢模态衰减约2.85倍。仍有误差越限，部分逐工况恢复退步，参考阶跃会短时限幅，完整保留这些取舍。

双击`Start-SecondOrder-PID.cmd`，或从本机v1.1.2便携包双击“启动文献PID改进任务.cmd”。两轮3852次仿真，新增17组PNG/SVG及12组阶段原图。[论文依据、参数和完整验收](docs/PID_PAPERS_RESULTS.md)

![文献PID改进](docs/design/pid-papers-final-overview.png)

## v1.1.1：二阶任务减少越限

**稳定性专项补充（2026-11-01）**：加入模态衰减门槛和120 s恢复检查，新增5392次闭环仿真。PD＋名义前馈研究候选的有限网格最慢衰减约9.17倍，脉冲最坏恢复58.12→18.10 s；新域内误差超标62→65，未通过替换验收，保留常用参数。全部否定结果和图片保留。[专项结果与适用限制](docs/SECOND_ORDER_STABILITY_RESULTS.md)

加入反例辅助整定、有限内部极点筛选和显式名义参考前馈。保持原测试范围及要求，在冻结后的同一批新输入上：域内未满足数量从128/128降至56/128，边界从32/32降至25/32；饱和与动作变化率越限均为0。平均误差降低，但域内误差越限数量增加，剩余问题完整保留。

双击`Start-SecondOrder-Refined.cmd`打开改进任务，或在v1.1.1主动测试页导入`configs/active-second-order-improved.json`。三轮共4848次闭环评价，245项测试通过；旧协议、数据和便携包保留。[参数、全部结果及限制](docs/SECOND_ORDER_REFINEMENT_RESULTS.md)

![二阶最终有限工况检查](docs/design/second-order-r3-validation-requirements-before-after.png)

## v1.1：主动寻找控制器的薄弱工况

新增“主动抗扰测试”桌面页：固定PID参数，联合搜索对象变化、测量延迟、扰动幅值、开始时刻和持续时间。根据已观察的约束余量选择下一工况，尝试多约束预算分配、重复失败区域抑制及定期全域探索。

- 在相同预算和共同初始输入下，对比随机、最远点空间覆盖、候选策略及3种消融；保存每次选择依据。
- 查看失败类型发现曲线、约束覆盖、工况分布和原始轨迹，独立复现选中工况，自动保存PNG/SVG和完整项目记录。
- 已运行三类对象、1404次闭环开发评价。二阶任务观察到描述性类型覆盖收益；一阶和四阶任务未体现该指标收益。**属于待研究的候选机制，未证明新颖性或总体优势。**

![v1.1二阶任务发现曲线](docs/design/v1.1-second-order-discovery.png)

[使用指南](docs/V1_1_GUIDE.md) · [预声明协议与相关工作](docs/V1_1_RESEARCH_PROTOCOL.md) · [完整开发结果及局限](docs/V1_1_PILOT_RESULTS.md)

![v1.1实际主动测试工作台](docs/design/v1.1-active-workbench.png)

v1.1本机238项测试、1404条独立PID/动力学核对、13个同包后台任务及125%/150%/200%缩放检查通过。[本轮验收与交付](docs/V1_1_VERIFICATION.md)

源码版本为1.1.2；本机便携包由`Start-ControlStressLab.cmd`优先启动。下方公开下载仍指向已发布的v1.0.0，新版发布链接以实际Release为准。

## 下载与运行

**[下载 v1.0.0 Windows x64 便携版](https://github.com/yuz237177-cyber/ControlStressLab/releases/download/v1.0.0/ControlStressLab-v1.0.0-Windows-x64.zip)**（约141 MB，无需安装Python）

[版本说明与全部附件](https://github.com/yuz237177-cyber/ControlStressLab/releases/tag/v1.0.0) · [SHA256校验清单](https://github.com/yuz237177-cyber/ControlStressLab/releases/download/v1.0.0/SHA256SUMS.txt)

1. 完整解压ZIP，保留同目录的 `_internal` 文件夹。
2. 双击 `ControlStressLab.exe`。
3. 进入“研究项目”，选择一阶、二阶或自定义四阶示例，点击“打开完整示例”。
4. 双击阶段列表查看实验、扫描、搜索、冻结验证和频域结果，再建立自己的模型与协议。

默认工作区为 `%LOCALAPPDATA%/ControlStressLab`，项目页显示实际保存位置。修改草稿不会重写历史结果；导出的 `.cslproj` 项目包可以在另一目录导入并继续分析。

已在Windows11 x64本机隔离Python路径后验证完整流程，并检查125%／150%／200%缩放。另一台全新Windows机器、不同显卡及Windows10兼容性仍需进一步复测。

## v1.0能做什么

| 模块 | 功能 |
|---|---|
| 通用模型 | 输入1～4阶连续实系数严格真有理SISO传递函数，分别定义控制与扰动通道、单位和初始状态；保存开环预览与采样矩阵 |
| 配对控制实验 | PI、抗饱和PID、双自由度PID；原内置对象另保留LADRC；在相同参考、扰动、噪声、延迟与限幅下比较 |
| 参数扫描 | 1～2轴有限网格，检查增益、时间尺度、噪声、延迟与扰动变化，定位不满足要求的原始工况 |
| 约束整定 | 预先声明误差、饱和比例及动作变化率要求，多工况搜索并比较误差与动作之间的取舍 |
| 冻结验证 | 保存主选与选择依据，在未参与选择的新工况上验证；保留失败记录，不根据验证结果重新排名选参 |
| 频域解释 | 对应实际数字PI/PID的Bode、未约消内部极点、S/T、参考／扰动通道和有限频段交越明细，保存逐点与正弦核对 |
| 完整项目 | 模型、协议、各阶段记录、观察历史与任务日志一起导出，迁移后按冻结指纹定位来源 |
| 可追溯产物 | 配置、模型快照、CSV、指标、PNG/SVG、离线HTML与文件校验值自动保存 |

### 频域与时域联动

![v1.0实际频域工作台](docs/design/v1.0-desktop-frequency.png)

频域对应未饱和、固定参数的数字控制器分支，保留采样、测量延迟、测量微分及滤波时序。内部稳定性与GM/PM分别报告；缺失、奇点或分辨率受限使用明确状态。有限频段采样不保证找到所有可能的交越。

LADRC的频域模型及通用对象兼容性尚未建立；当前不以近似PID替代。MIMO、直接状态空间编辑、系统辨识和硬件实时闭环不属于v1.0范围。

### 围绕一个问题组织实验

![v1.0实际项目主页](docs/design/v1.0-desktop-project.png)

项目围绕“模型 → 要求 → 搜索 → 选择 → 冻结 → 验证”组织。阶段标记表示记录已保存，是否满足要求请打开对应结果查看。克隆项目继承已观察输入，不能把看过的数据重新当作新验证工况。

三套示例覆盖一阶过程、二阶振荡与自定义四阶对象。每套包含实际运行的实验、扫描、搜索、冻结、验证和频域结果。

## 验证与证据

v1.0本机验收结果：

- **231项测试通过**，包含20项Qt交互、11项频域与5项项目／原子写入检查。
- 独立参考检查12个频域控制器案例、60条PID／协议记录和41条通用四阶对象轨迹。
- 隔离外部Python配置后，12个后台任务均使用便携包内的程序，完成项目迁移后的验证和频域重算。
- 保存17张实际窗口截图；三套完整示例保留102组PNG/SVG以及全部原始轨迹。
- 原有报告、图片和历史证据包继续保留。

这些数字描述本机已执行的检查，不代表所有平台或全部模型均通过验证。线上检查状态以[GitHub Actions](https://github.com/yuz237177-cyber/ControlStressLab/actions/workflows/tests.yml)为准。

[桌面使用指南](docs/V1_0_DESKTOP_GUIDE.md) · [交付验收与适用边界](docs/V1_0_DESKTOP_VERIFICATION.md) · [模型数学口径](docs/V1_0_GUIDE.md)

## 从源码运行与复现

需要Python 3.10+：

```sh
python -m pip install -e ".[gui]"
python run_gui.py
```

仅使用原有内置对象的核心仿真不依赖第三方数值库；通用模型需要 `.[analysis]`，绘图需要 `.[charts]`。桌面依赖集合已包含二者。

```sh
python -m controlstresslab.experiment --config configs/experiment-transfer-function.json --output outputs/my-experiment --plots
python -m controlstresslab.frequency --output outputs/my-frequency --plots
python -m controlstresslab.active --config configs/active-second-order.json --output outputs/my-active --plots
python -m controlstresslab.tuning --config configs/tuning-transfer-function.json --output outputs/my-search --plots
python -m unittest discover -s tests -v
```

输出目录必须是新目录。原始HTML报告需下载后在本机打开；GitHub网页不直接运行离线HTML。

在Windows上重新构建便携包：

```sh
python -m pip install -e ".[gui,build,reference]"
python scripts/build_desktop.py --verify
```

构建脚本生成完整示例、独立程序、迁移和缩放检查、逐文件清单及ZIP；已有交付目录不会覆盖。[详细构建与使用说明](docs/V1_0_DESKTOP_GUIDE.md)

## 设计记录与后续研究

| 内容 | 入口 |
|---|---|
| 版本与兼容范围 | [CHANGELOG](CHANGELOG.md) · [路线图](docs/ROADMAP.md) |
| 本轮验收状态 | [校验记录](docs/VERIFICATION_STATUS.md) |
| 多工况约束整定 | [协议](docs/V0_8_EXPERIMENT_PROTOCOL.md) · [功能说明](docs/V0_8_GUIDE.md) |
| 扫描与跨实验对照 | [v0.6说明](docs/V0_6_GUIDE.md) |
| 历史GUI与结果 | [v0.9界面记录](docs/V0_9_GUI_GUIDE.md) · [v0.4历史版本](https://github.com/yuz237177-cyber/ControlStressLab/releases/tag/v0.4.0) |
| 研究计划 | [v2.0科研路线](docs/V2_0_RESEARCH_PLAN.md) |

v2.0计划围绕有限预算下的约束感知工况采样开展本科研究，先做文献核对与基线复现，再进行预声明实验和独立验证。目前不宣称方法新颖性或已取得论文结果。

## License

[MIT](LICENSE)。Windows包另附所用第三方组件的许可文本。
