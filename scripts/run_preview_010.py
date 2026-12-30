"""Run one frozen 0.10s research profile and export its unmodified reference/error."""
import argparse,importlib,json,math,sys,uuid
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from controlstresslab.experiment import scenario_for,plant_for_config,atomic_json,sha
from controlstresslab.simulation import simulate
from controlstresslab.metrics import evaluate
from controlstresslab.cli import write_csv
from controlstresslab.coverage import COLUMN_MAP
from controlstresslab.tuning_protocol import input_payload,digest
def read(p):return json.loads(Path(p).read_text(encoding='utf-8'))
def checked_profile(profile):
    evidence=profile['evidence']
    freeze_path=ROOT/evidence['frozen_selection_file']
    if sha(freeze_path)!=evidence['frozen_selection_sha256']:
        raise ValueError('冻结记录校验不一致')
    freeze=read(freeze_path)
    ctrl=profile['controller']
    if (ctrl['module'], ctrl['factory'], ctrl['parameters']) != (
            freeze['factory_module'], freeze['factory_class'], freeze['chosen']['parameters']):
        raise ValueError('控制器或参数与冻结主选不一致')
    for name,h in freeze['source_sha256'].items():
        if sha(ROOT/name)!=h:
            raise ValueError('研究源码或原始证据已改变，请重新检查 '+name)
    if 'validation_receipt_sha256' in evidence or 'validation_receipt_file' in evidence:
        receipt_path=(ROOT/evidence['validation_receipt_file'] if 'validation_receipt_file' in evidence
                      else freeze_path.with_name('validation-receipt.json'))
        if 'validation_receipt_sha256' in evidence and sha(receipt_path)!=evidence['validation_receipt_sha256']:
            raise ValueError('验收回执校验不一致')
        receipt=read(receipt_path)
        if receipt.get('frozen_selection_sha256',sha(freeze_path))!=sha(freeze_path):
            raise ValueError('验收回执与冻结主选不一致')
    if profile.get('require_frozen_environment'):
        import platform, numpy, scipy, clarabel
        current=dict(python=platform.python_version(),numpy=numpy.__version__,
                     scipy=scipy.__version__,clarabel=clarabel.__version__)
        if current!=freeze['environment']:
            raise ValueError(f"复现所需版本为 {freeze['environment']}，当前版本为 {current}")
    return freeze_path,freeze

def check_case(c):
    p=c['plant'];s=c['conditions'];r=c['reference'];d=c['disturbance']
    assert c['model']=='second_order' and .5<=p['mass_kg']<=1.8
    assert p['damping_N_s_m']==.6 and p['stiffness_N_m']==4. and p['initial_output']==p['initial_velocity_m_s']==0.
    assert s['dt_s']==.02 and s['duration_s']==12. and s['input_limit']==5. and s['noise_std']==.005 and s['evaluation_start_s']==.5
    assert 0<=s['measurement_delay_s']<=.1 and abs(s['measurement_delay_s']/.02-round(s['measurement_delay_s']/.02))<1e-8
    assert r['kind']=='step' and r['amplitude']==.5 and r['offset']==0. and r['start_s']==.5
    assert d['kind']=='pulse' and abs(d['amplitude'])<=2. and d['offset']==0. and 1.2-1e-12<=d['start_s']<=7.8+1e-12 and .6-1e-12<=d['pulse_width_s']<=2.4+1e-12
    scenario_for(c)
def main():
    if not __debug__:
        raise RuntimeError('请在未禁用断言的环境运行研究配置')
    parser=argparse.ArgumentParser(description='0.10秒/5N冻结研究配置：单次运行并保存原始CSV和图片')
    parser.add_argument('--profile',default=str(ROOT/'configs/research-preview-010.json'))
    parser.add_argument('--case',dest='case_file',help='可选：同研究范围的实验JSON')
    parser.add_argument('--output',help='必须是尚不存在的输出目录')
    args=parser.parse_args();profile=read(args.profile);freeze_path,freeze=checked_profile(profile)
    c=read(args.case_file) if args.case_file else profile['default_experiment'];check_case(c)
    out=Path(args.output).resolve() if args.output else ROOT/'outputs'/('preview-010-run-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6])
    if out.exists():raise FileExistsError(out)
    s=scenario_for(c);cls=getattr(importlib.import_module(freeze['factory_module']),freeze['factory_class'])
    # Only reference samples and frozen coefficients are constructor inputs; actual mass/load stay with the simulator.
    controller=cls([s.reference.at(k*s.dt_s) for k in range(601)],**freeze['chosen']['parameters'])
    run=simulate(plant_for_config(c),controller,s);metrics=evaluate(run)
    out.mkdir(parents=True);atomic_json(out/'config.json',c);atomic_json(out/'profile.json',profile);atomic_json(out/'input.json',input_payload(c))
    write_csv(out/'trace.csv',[{a:row[b] for a,b in COLUMN_MAP.items()} for row in run.rows]);write_csv(out/'observer.csv',controller._observer_log)
    if hasattr(controller,'pulse_log'):write_csv(out/'pulse-fit.csv',controller.pulse_log)
    nrmse=None if metrics['rmse_rad_s'] is None else metrics['rmse_rad_s']/.5
    variation=None if metrics['input_total_variation_V'] is None else metrics['input_total_variation_V']/57.5
    qp_bad=sum(not r['solver_success'] for r in controller._observer_log);gradient=max((r['projected_gradient'] for r in controller._observer_log),default=None)
    passed=run.status=='completed' and nrmse is not None and nrmse<=.05 and variation is not None and variation<=2 and metrics['saturation_fraction']<=.1 and qp_bad==0 and gradient is not None and gradient<=1e-7
    result=dict(status=run.status,reason=run.reason,nrmse=nrmse,input_variation_rate=variation,metrics=metrics,passed=passed,controller=run.controller,
        input_sha256=digest(input_payload(c)),trace_sha256=sha(out/'trace.csv'),frozen_selection_sha256=sha(freeze_path),solver_unsuccessful_steps=qp_bad,maximum_solver_residual=gradient,
        scope='Single user run or deterministic integration replay; not another independent validation cohort')
    atomic_json(out/'run.json',result)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np
    t=np.array([r['time_s'] for r in run.rows]);y=np.array([r['true_output_rad_s'] for r in run.rows]);ref=np.array([r['reference_rad_s'] for r in run.rows])
    fig,axes=plt.subplots(3,1,figsize=(13,9),sharex=True,layout='constrained')
    axes[0].plot(t,y,lw=2,label='Output');axes[0].plot(t,ref,'--',label='External reference (scoring)')
    offset=profile['controller']['parameters'].get('internal_reference_offset',0.)
    internal=[v.get('effective_target',v.get('internal_target',ref[k]+(offset if t[k]>=.5-1e-12 else 0.))) for k,v in enumerate(controller._observer_log)]
    axes[0].plot(t[:len(internal)],internal,':',label='Internal target');axes[0].legend();axes[0].set_ylabel('Output / m')
    axes[1].plot(t,ref-y,lw=1.8);axes[1].set_ylabel('External-reference error / m')
    axes[2].plot(t,[r['applied_V'] for r in run.rows],lw=1.6);axes[2].set(xlabel='Time / s',ylabel='Actual input / N')
    for ax in axes:ax.grid(alpha=.15);ax.axvspan(0,.5,color='#ddd',alpha=.3)
    error_text=f'{100*nrmse:.4f}%' if nrmse is not None else 'unavailable';variation_text=f'{variation:.4f}/s' if variation is not None else 'unavailable'
    fig.suptitle(f'NRMSE {error_text} | input variation {variation_text}')
    for ext in ('png','svg'):fig.savefig(out/f'trajectory.{ext}',dpi=170)
    plt.close(fig)
    (out/'report.html').write_text(f'''<!doctype html><meta charset="utf-8"><title>0.10秒研究单次运行</title><style>body{{font:18px/1.8 "Microsoft YaHei",sans-serif;max-width:1300px;margin:32px auto}}img{{width:100%}}</style><h1>本次运行：{'同时通过要求' if passed else '未同时满足要求'}</h1><p>NRMSE {error_text}，动作变化率{variation_text}；误差按原0.5米参考计入，图中同时保留内部目标。判据仅适用于本次12秒合成仿真。</p><a href="trajectory.svg"><img src="trajectory.png"></a><p><a href="trace.csv">完整原始CSV</a> · <a href="run.json">精确指标</a> · <a href="profile.json">研究配置</a></p>''',encoding='utf-8')
    print(json.dumps(dict(report=str(out/'report.html'),nrmse=nrmse,input_variation_rate=variation,passed=passed),ensure_ascii=False))
if __name__=='__main__':main()
