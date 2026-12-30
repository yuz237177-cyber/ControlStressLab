"""Write the final result from audited summaries, including modest gains and costs."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];REVIEW=ROOT/'outputs/pid-observer-joint-review'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def main():
    s=read(REVIEW/'summary.json');path=ROOT/'docs/PID_OBSERVER_JOINT_RESULTS.md'
    if path.exists():raise FileExistsError(path)
    if not s['approved']:
        path.write_text(f'''# v1.1联合整定：本轮无合格替换

2026-11-02。分别预声明96项联合参数和后续20项参考通道组合，合计{s['new_research_runs']}次研究仿真。保留原始失败，不把两个阶段包装成一次成功。当前方案未通过全部误差、衰减、恢复及冻结验收条件，保留现有预设。

[完整可视报告](../outputs/pid-observer-joint-review/report.html)与[汇总](../outputs/pid-observer-joint-review/summary.json)保存所有结果和{s['figure_pairs']}组PNG/SVG。全部是合成仿真和有限模型证据，不构成全域或硬件稳定性证明。
''',encoding='utf-8');return
    groups=s['fresh_groups'];records=[]
    for f,label in (('fresh_domain','新域内 / 128'),('boundary','新边界 / 32')):
        b=groups[f]['baseline'];c=groups[f]['improved']
        records.append(f"| {label}：误差越限 | {b['violations']['error_max']} | {c['violations']['error_max']} |")
        records.append(f"| {label}：平均NRMSE | {b['mean']['normalized_rmse']:.6f} | {c['mean']['normalized_rmse']:.6f} |")
        records.append(f"| {label}：平均动作变化率 / s | {b['mean']['input_variation_rate']:.6f} | {c['mean']['input_variation_rate']:.6f} |")
        records.append(f"| {label}：平均饱和占比 | {b['mean']['saturation_fraction']:.3%} | {c['mean']['saturation_fraction']:.3%} |")
    rows='\n'.join(records);btotal=sum(g['baseline']['violations']['error_max'] for g in groups.values());ctotal=sum(g['improved']['violations']['error_max'] for g in groups.values())
    repaired=sum(g['repaired'] for g in groups.values());regressed=sum(g['regressed'] for g in groups.values())
    recovery=s['recovery'];rec={cid:{'initial':max(r['recovery_after_release_s'] for r in recovery if r['candidate_id']==cid and r['family']=='initial_offset'),'pulse':max(r['recovery_after_release_s'] for r in recovery if r['candidate_id']==cid and r['family']!='initial_offset')} for cid in (0,1)}
    parameter=s['phases'][1]['candidate']['parameters'];regression='\n'.join(f"- `{r['case_id']}`：质量{r['point']['plant.mass_kg']:.4f}kg、延迟{r['point']['conditions.measurement_delay_s']:.2f}s；CSV：`{r['trace']}`。" for r in s['fresh_regressions'])
    path.write_text(f'''# v1.1联合设计结果：参考通道协调降低部分误差

2026-11-02。按用户确认的“减少误差、提高精度、增强稳定性”目标，使用既有control-stability-research与experimental-design skill。先运行96项观测补偿/外层PID联合候选，再根据已观察失败另立20项参考通道协调协议。两轮合计{s['new_research_runs']}次新增研究仿真，分别保存原协议、否定结果和全部原始依据。

## 最终通过的改变

胜出方案只将当前预测观测PID的**参考微分权重从0.5改为1.0**；kp/ki/kd、滤波、积分、观测带宽6、补偿比例0.25、名义质量0.5、前馈4与预测权重1均保留。收益来自已有双自由度参考通道协调，不能归因为新增扰动估计理论或反馈稳定余量提高。

通过全部预声明门槛、独立复算、冻结隔离和新输入验收，新增源码研究预设`active-second-order-joint.json`。旧预设、图片和便携包保留。本轮未构建新的免Python独立程序，也未发布GitHub版本。

## 同一批全新输入的配对结果

| 指标 | 当前基线 | 新冻结方案 |
|---|---:|---:|
{rows}
| 总误差越限 / 160 | {btotal} | {ctotal} |

使用新种子182101–182104/183991，先冻结唯一候选3，再执行同一批160输入的320次配对检查；这些输入未参与选择。修复{repaired}项、新增{regressed}项退步，所有饱和/动作越限保持0。仍有{ctotal}项误差不达标。

上一轮的53项、此前开发集的77项与这里的{btotal}项属于不同输入集合，不做跨种子直接比较。本轮改善只根据上表同输入配对得出。平均动作变化率、饱和占比都略有增加，这是参考整形改变后的实际代价，不因其仍达标而省略。

![新输入配对](design/pid-observer-joint-fresh-overview.png)

## 稳定性与恢复

完整内部模型在原80点网格仍为Schur稳定，最小模态衰减约0.141508/s，与原方案保持同一水平。参考D权重改变外部参考通道，不能因此宣称自主反馈稳定性增强。

120s回归中，初值最坏恢复{rec[0]['initial']:.2f}→{rec[1]['initial']:.2f}s，大脉冲最坏恢复{rec[0]['pulse']:.2f}→{rec[1]['pulse']:.2f}s。所有最后10s误差≤0.01，持续负载与刚度偏差回归通过。逐工况变化和所有轨迹保留；本轮是误差小幅改善、稳定性要求保持，不表示v1.1三项目标已经全部完成。

上述结论仅覆盖合成仿真、已知固定整数拍测量延迟、固定名义模型和有限参数点，没有连续域、任意切换、饱和全局或硬件稳定性证明。控制器只收到可用测量、声明的样本年龄和实际历史输入，不读取真实质量或注入扰动。

## 两轮过程与退步

第一轮96项中22项Schur、5项达到原衰减下限；1200次开发后无合格新方案。候选70的越限77→76，但平均与最坏误差退步，未进入新验证。

另立第二轮协议，在上述5组完整反馈锚点上比较参考D权重0.25/0.5/0.75/1，共20项；4800次开发后两项短时合格，两项均进入长时并通过。按事先排序冻结候选3；其参数除参考D权重外与基线相同。这是由失败启发的后续研究，不能包装成一次预实验就成功。

新输入中的退步全部保存：

{regression}

## 运行与审计

本机双击`Start-SecondOrder-Joint.cmd`运行当前源码GUI中的新研究预设，需要已有Python/桌面依赖。[主动测试配置](../configs/active-second-order-joint.json)与[单次实验配置](../configs/experiment-second-order-joint.json)保留完整精度；旧入口`Start-SecondOrder-Observer.cmd`继续使用原方案。

两轮独立审计不导入产品模块，核对控制/观测递推、实际输入历史、限幅、指标、物理回放与全部3495个已检查筛选点，并核对预算选取、候选评分、冻结记录、160个新输入指纹和配对汇总。准确仿真数为{s['new_research_runs']}，按各阶段完整记录相加。

产品算法代码未修改，既有267项核心回归是此前记录；本轮另核对新配置在源码GUI真实后台子进程中的执行及完整采样模型的阶跃/正弦一致性，不把旧测试说成重新运行。

[可视报告](../outputs/pid-observer-joint-review/report.html)保存{s['figure_pairs']}组PNG/SVG、全部轨迹链接和逐项退步；[机器汇总](../outputs/pid-observer-joint-review/summary.json)、[冻结参数](../outputs/pid-observer-reference-2026-11-02/joint_reference_followup/selection.json)、[独立核对](../outputs/pid-observer-reference-2026-11-02/joint_reference_followup/independent-audit.json)、[冻结/选择核对](../outputs/pid-observer-reference-2026-11-02/selection-audit.json)与[配对汇总核对](../outputs/pid-observer-reference-2026-11-02/validation-summary-audit.json)保存依据。

[第一轮协议](PID_OBSERVER_JOINT_PROTOCOL.md)与[后续协议](PID_OBSERVER_REFERENCE_PROTOCOL.md)分别保留。全部[证据ZIP](../dist/ControlStressLab-pid-observer-joint-evidence-2026-11-02.zip)及[校验回执](../dist/ControlStressLab-pid-observer-joint-evidence-2026-11-02.json)保存输入、原轨迹、图表、源码、skill快照和逐文件SHA256，不包含Python/GUI运行时。
''',encoding='utf-8')
    print(path)
if __name__=='__main__':main()
