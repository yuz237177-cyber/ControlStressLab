# 闭环日志故障诊断 · 复现说明

[第四组结果和补测](../docs/LOG_DIAGNOSIS_04_RESULTS.md) · [离线交互页面](../examples/log-diagnosis.html) · [公开逐条表](../reports/log-diagnosis-04/)

页面无需依赖。下载 HTML 后用浏览器打开。三种方法可切换，点击混淆矩阵中的数字查看对应工况、五个残差、判定与拟合值。页面仅显示第四组主实验，04B 和 04C 独立提供结果表。

## 快速核对公开数据

在仓库根目录执行 `python -m unittest discover -s tests -p test_diagnosis_evidence.py`。只需 Python 标准库，即可核对文件校验值、配对数量和每组正确、误判、修复与退步数。复算原始物理轨迹请按下文重建。

## 从源码重建

在项目根目录执行。主环境为 Python 3.12、NumPy、SciPy、Matplotlib，可用 `python -m pip install ".[analysis,charts]"` 安装。制图使用 Microsoft YaHei。独立复核使用含 NumPy、SciPy 的 Python 3.9.13，示例中用环境变量 AUDIT_PY 指向它。离线页面测试需要 Node、Playwright 和 Chrome。

这批实验可从单独的源码副本生成。已提供旧数据的 8,830 个输入指纹，不必下载此前各轮的原始日志。本机若有第三组完整归档会额外比对。新建输出时重新生成时间和文件指纹，比较数值与输入指纹。保留已有输出，不要在原目录覆盖不同版本。

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = $null
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
python diagnosis/study.py freeze
python diagnosis/study.py simulate
python diagnosis/study.py predict
python diagnosis/study.py score
& $env:AUDIT_PY -B diagnosis/audit_raw.py
& $env:AUDIT_PY -B diagnosis/audit_plan.py
& $env:AUDIT_PY -B diagnosis/audit_gate.py
& $env:AUDIT_PY -B diagnosis/audit_decisions.py
python diagnosis/refit_exploration.py
python diagnosis/build_report.py
python diagnosis/plots.py
node diagnosis/check_page.cjs
python diagnosis/transfer.py freeze
python diagnosis/transfer.py compute
python diagnosis/transfer.py score
& $env:AUDIT_PY -B diagnosis/audit_transfer.py
python diagnosis/edge.py freeze
python diagnosis/edge.py compute
python diagnosis/edge.py score
& $env:AUDIT_PY -B diagnosis/audit_edge.py
```

每步退出码为零再继续。主实验、补充验证和边界补测目录依次为 `outputs/log-diagnosis-04`、`outputs/log-diagnosis-04b`、`outputs/log-diagnosis-04c`。每组保留冻结清单、含种子的计划、原始轨迹、四列盲化日志、未解标签的判定、逐条结果及复核信息。

主实验字段 gated、profile、nominal 分别表示先检查一致性、估计质量后比较改善分数、固定质量后比较改善分数。后两组比较 profile 与 refined。独立复核覆盖两者的判定及重新估计的参数。后两组保留的旧 gate 和 gated 是附加记录，不用于两组比较。
