"""Preserve original figure and save a readable overview after visual QA."""
import json,shutil
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'outputs/pulse-compensation-2026-11-02'
def main():
    summary_path=OUT/'summary.json';s=json.loads(summary_path.read_text(encoding='utf-8'));name='joint-goals-reviewed'
    if (OUT/f'figures/{name}.png').exists():raise FileExistsError(name)
    plt.rcParams.update({'font.size':11,'axes.titleweight':'bold','axes.labelweight':'bold'})
    fig,axes=plt.subplots(2,3,figsize=(16,9),layout='constrained');names=['Current baseline','Candidate 2','Candidate 9'];colors=('#647b92','#c98a46','#198675')
    for ax,key,label in zip(axes.flat,('unmet','mean_nrmse','worst_nrmse','minimum_decay_per_s','mean_action'),('Unmet / 240 observed inputs','Mean NRMSE','Worst NRMSE','Worst finite-grid decay / s','Mean action variation / s')):
        bars=ax.bar(names,[r[key] for r in s['summaries']],color=colors);ax.bar_label(bars,fmt='%.0f' if key=='unmet' else '%.4f',padding=3);ax.set_title(label);ax.margins(y=.17);ax.grid(alpha=.15)
    ax=axes[1,2];bars=ax.bar(['Proposed','Schur','Decay floor','All short gates'],[32,11,3,0],color=['#647b92','#7d99aa','#c98a46','#198675']);ax.bar_label(bars,padding=3);ax.set_title('Candidate screening\nBaseline included in first three counts',fontsize=11);ax.margins(y=.1);ax.grid(alpha=.15)
    fig.suptitle('v1.1 requires accuracy and stability together: no new candidate accepted')
    for ext in ('png','svg'):
        path=OUT/f'figures/{name}.{ext}';fig.savefig(path,dpi=170);shutil.copyfile(path,ROOT/f'docs/design/pulse-compensation-{name}.{ext}')
    plt.close(fig)
    (OUT/'summary-initial.json').write_bytes(summary_path.read_bytes());s['figures'].append(name);s['figure_pairs']=7;s['displayed_figure_pairs']=6;s['original_draft_preserved']=True
    summary_path.write_text(json.dumps(s,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    report=OUT/'report.html';report.write_text(report.read_text(encoding='utf-8').replace('figures/joint-goals.','figures/joint-goals-reviewed.'),encoding='utf-8')
    doc=ROOT/'docs/PULSE_COMPENSATION_RESULTS.md';doc.write_text(doc.read_text(encoding='utf-8').replace('design/pulse-compensation-joint-goals.png','design/pulse-compensation-joint-goals-reviewed.png').replace('保存6组PNG/SVG和全部轨迹','保存6组展示PNG/SVG、1组首稿及全部轨迹').replace('ControlStressLab-pulse-compensation-evidence-2026-11-02.','ControlStressLab-pulse-compensation-evidence-2026-11-02-reviewed.'),encoding='utf-8')
    print('Saved reviewed overview; original PNG/SVG and initial archive preserved')
if __name__=='__main__':main()
