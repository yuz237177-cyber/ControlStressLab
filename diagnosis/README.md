# 闭环日志故障诊断 · 复现说明

## 第六组 · 零点与漂移实验台

[研究报告](../docs/LOG_ZERO_06_RESULTS.md) · [协议](../docs/LOG_ZERO_06_PROTOCOL.md) · [离线页面](../examples/log-zero.html) · [公开表](../reports/log-zero-06/)

页面无需安装依赖。导入两份动态 CSV 和一份静止 CSV，列名、单位和采样要求见页面底部。示例 #214 的目标 0963 与夹具错位压力任务 0105 共用零点文件 0963。公开表中的 a、b 是首次源和目标的编号，a2、b2 是重做动态实验的两份记录，z 是零点文件编号。保留前导零。动态文件在 signals 子目录，静止文件在 static，均以编号命名。raw 保留用于复算的完整动态真值。

只核对公开证据可在仓库根目录运行 `python -m unittest discover -s tests -p test_zero_evidence.py`。全部重建请用独立源码副本，主环境 Python 3.12，安装 `python -m pip install ".[analysis,charts]"`。AUDIT_PY 指向含 NumPy 和 SciPy 的 Python 3.9。页面核对使用 Node、Playwright 和 Chrome。已附历史输入指纹，无需先运行旧实验。

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = $null
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
python diagnosis/study_zero.py freeze
python diagnosis/study_zero.py compute
python diagnosis/study_zero.py score
& $env:AUDIT_PY -B diagnosis/audit_zero.py
node diagnosis/verify_zero_js.cjs
python diagnosis/build_zero.py
node diagnosis/check_zero_page.cjs
python diagnosis/plot_zero.py
```

各步成功后再继续。归档在 `outputs/log-zero-06/`。独立复算见 check.json，浏览器模型核对见 browser-model.json，页面测试生成 page-check.json。构建时逐字节比对已有公开 CSV。若计算环境不同，请在单独副本中使用空的 `reports/log-zero-06/` 保存新输出，保留原件并比较数值与分类。制图使用 Microsoft YaHei。

## 第五组 · 微小变化复测台

[结果报告](../docs/LOG_WEAK_05_RESULTS.md) · [登记协议](../docs/LOG_WEAK_05_PROTOCOL.md) · [离线页面](../examples/log-weak.html) · [公开数据](../reports/log-weak-05/)

页面直接打开即可使用。校准和验证逐条表分开，示例及验证记录按工况编号、噪声类型和目标类别共同索引。数据列 a、b 是首次源与目标的文件编号，a2、b2 是复测编号，保留前导零。score 是首次校正分数，score2 是两次合并后的分数。repeat 只依据首次分数，值为 1 代表选择追加复测。selective 是最终结果。

在仓库根目录运行 `python -m unittest discover -s tests -p test_weak_evidence.py` 可直接核对公开表、阈值、错误数、同成本均匀复测和离线文件。下列重建在独立副本执行。环境与第四组相同，AUDIT_PY 指向装有 NumPy、SciPy 的 Python 3.9。已有两份文本指纹，重跑时无需旧归档。建议先将独立副本里的公开数据目录和 HTML 另行保留，用于跨环境比较。

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = $null
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
python diagnosis/study_weak.py freeze
python diagnosis/study_weak.py calibrate
& $env:AUDIT_PY -B diagnosis/audit_weak.py calibration
python diagnosis/study_weak.py validate
python diagnosis/study_weak.py score
& $env:AUDIT_PY -B diagnosis/audit_weak.py validation
node diagnosis/verify_weak_js.cjs
python diagnosis/build_weak.py
node diagnosis/check_weak_page.cjs
python diagnosis/plot_weak.py
```

每步成功后再继续。全部原始轨迹、盲化 CSV、计划、评分和独立检查保存在 `outputs/log-weak-05/`。校准和验证输入分别位于 calibration、validation。复建公开表时会逐字节检查同名 CSV，若跨环境出现浮点差异，保留原件并在单独副本使用空的 `reports/log-weak-05/` 重建，再比较数值与分类。页面检查回执生成在 `outputs/log-weak-05/page-check.json`。Windows 上的制图环境使用 Microsoft YaHei。

## 第四组 · 四类单项变化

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
