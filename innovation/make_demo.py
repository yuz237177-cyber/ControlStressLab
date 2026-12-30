"""A small self-contained demo with paired four-column logs and no local file dependencies."""
from zipfile import ZipFile,ZIP_DEFLATED,ZipInfo
from lab_io import ROOT,OUT,read,sha,rows

ARCHIVE=OUT/'ControlStressLab-demo.zip'
HOME=ROOT/'outputs/log-compatibility-03'
REPEAT=ROOT/'outputs/log-replay-noise-02'
GUIDE="""ControlStressLab 闭环日志实验室
=============================

请完整解压后打开 log-replay.html。所有计算和数据都在本机，无需安装、联网或连接控制器。
这些结果来自合成仿真。这里检验预测和日志可比性，不能代替实物试验或稳定性分析。

一分钟演示
1. 在“换控制器”中对比“反馈放大”和“反向替换”。切到“误差分解”，注意两条曲线会相互抵消。
2. 选择“复验预算”，把比例放在 20%。查看 38 条漏掉的高误差预测，并打开 #146。
3. 选择“重复噪声”，点“查看最小校正值”，换一对编号。负值按原样保留。
4. 在“换控制器”中点“负载变化”。切换到“负载不变”，再对比“同负载误报”和“微小变化漏检”。

自己配对
logs/replay-221 下先导入 source.csv，选 100 ms 延迟和 PI，随后导入候选复验 target.csv。
这两条日志共享一份噪声，测量预测误差应为 89.613 mm。这个量不等于真实位置跟踪误差。
logs/check-003 下导入 source.csv，选 0 ms 延迟和 PI。依次导入 match.csv 与 shift10.csv。
前者同负载，后者幅值改变 0.10 N。四份候选复验共用相同的新噪声，源日志使用另一份噪声。
每条日志只有时间、参考、到达测量和实控力，单位依次为秒、米、米和牛顿。

核对数据
figures 包含五幅结果图。tables 保留各阶段的汇总、逐对误差及反例。表中个别路径指向研究机原始归档。
这个小包用于课堂演示和数据阅读，不包含全量研究归档，不能用来重建所有仿真。
"""


def make():
    assert read(OUT/'browser-check.json')['passed']
    assert read(HOME/'independent-check.json')['passed']
    assert read(REPEAT/'independent-check.json')['passed']
    files={'log-replay.html':ROOT/'examples/log-replay.html',
           'logs/replay-221/source.csv':OUT/'fresh/signals/PID_aw-221.csv',
           'logs/replay-221/target.csv':OUT/'fresh/signals/PI-221.csv'}
    for r in rows(HOME/'pairs.csv'):
        if r['index']=='3':
            assert int(r['delay'])==0
            files['logs/check-003/source.csv']=HOME/'signals'/r['source']
            files['logs/check-003/'+r['stage']+'.csv']=HOME/'signals'/r['target']
    for f in sorted((ROOT/'docs/design').glob('log-replay-01-*.png')):
        files['figures/'+f.name]=f
    for folder,names,prefix in [(OUT/'fresh',('pairs','diagnosis','budget','subgroups','worse-than-nominal'),'replay'),
                                (REPEAT,('scores','routes'),'noise'),(HOME,('groups','pairs'),'check')]:
        for name in names:
            files['tables/'+prefix+'-'+name+'.csv']=folder/(name+'.csv')
    data={k:v.read_bytes() for k,v in files.items()}
    data['使用说明.txt']=GUIDE.replace('\n','\r\n').encode('utf-8-sig')
    with ZipFile(ARCHIVE,'w') as z:
        for k,v in data.items():
            z.writestr(ZipInfo(k,(2026,12,30,0,0,0)),v,compress_type=ZIP_DEFLATED,compresslevel=6)
    with ZipFile(ARCHIVE) as z:
        assert z.testzip() is None and len(z.namelist())==len(data)
        assert all(z.read(k)==v for k,v in data.items())
    print(len(data),ARCHIVE.stat().st_size,sha(ARCHIVE))


if __name__=='__main__':
    make()
