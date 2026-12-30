# v1.1 主动抗扰测试

版本1.1.0，2026-11-01。定位：将候选创新机制落到可操作软件和可复现开发实验。本轮没有改变PID结构或完成自动闭环重新整定，不宣称形成论文创新结论。

## 使用方式

1. 双击根目录`Start-ControlStressLab.cmd`，或打开`dist/v1.1.0/ControlStressLab/ControlStressLab.exe`。
2. 进入“主动抗扰测试”，可直接运行默认协议；或在实验页设置对象和控制器，再点“使用当前实验”。该入口固定使用抗饱和PID，其他PI/PID结构可通过导入协议选择。
3. “编辑范围与方法”打开原生表单，设置对象参数、噪声/延迟、扰动幅值、开始时刻和脉冲宽度范围；勾选误差、饱和比例、动作变化率要求及对照/消融方法。
4. 声明每方法预算、重复种子、工况池大小、共同初始数和独立检查数。初始工况包含在各方法预算内。非法时序或超过总资源限制时，任务会在创建结果前拒绝。
5. 开始后在后台运行，可取消。结果页查看失败类型发现、约束覆盖、违反次数、工况分布或选中工况轨迹。展开下方表格查看每个完整重复的结果。
6. “打开原始数据”打开对应CSV；“独立复现此工况”用全部原始精度执行一次新实验，不经过普通表单的六位小数转换。不会改写原搜索结果。
7. “打开报告”和“导出完整报告”保留协议、选择日志、模型快照、轨迹及PNG/SVG。当前有研究项目时，结果自动登记，并随`.cslproj`迁移。

## 源码与命令行

```sh
python -m pip install -e ".[gui]"
controlstresslab-active --config configs/active-second-order.json --output outputs/my-active --plots
python scripts/check_active_evidence.py --suite outputs/my-active --output outputs/my-active-audit.json
python scripts/run_active_pilot.py --output outputs/new-pilot
```

最后一条依次运行已声明的一阶、二阶和四阶对象任务，共1404次评价。输出目录必须是新目录。内置对象不画图时核心搜索无需第三方数值库；通用传递函数需要analysis依赖，绘图需要charts依赖。

## 保存的研究依据

| 文件 | 含义 |
|---|---|
| config.json / plan.json | 运行前固定的协议、每重复工况池、独立检查输入和方法顺序 |
| decisions.json | 每次选择的候选索引、历史观察数量、聚焦要求、预测余量和分数组成 |
| runs/*.csv / *.json | 每次闭环原始轨迹、指标、要求违反、模型与输入指纹 |
| summary.json / comparison.csv | 完整重复、成本曲线、典型失败归档和独立检查结果 |
| figures/*.png / *.svg | 发现曲线、约束覆盖、违反次数、搜索分布及代表轨迹，5组双格式图 |
| source/ / checksums.json / status.json | 执行源码快照、逐文件校验和权威完成状态 |

策略的公式、基线区别、成本定义和证据边界见[预声明研究协议](V1_1_RESEARCH_PROTOCOL.md)。首轮结果见[开发预实验记录](V1_1_PILOT_RESULTS.md)。旧版全部数据、图片与便携包保留。
