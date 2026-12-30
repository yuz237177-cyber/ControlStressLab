# 闭环日志实验室 · 使用与复核

[项目研究总结](../docs/LOG_REPLAY_RESULTS.md) · [便携版](../examples/log-replay.html) · [本机完整版](../outputs/log-replay-01/lab.html)

## 本地演示

在 Windows 下双击 [Start-Log-Replay.cmd](../Start-Log-Replay.cmd)。若没有本机实验归档，会打开便携版。也可以直接在浏览器中打开便携版 HTML。页面包含脚本、参数和数据，不需要服务器，不会向设备发指令。完整与便携两版均可离线导入与导出 CSV。

| 内容 | 完整版 | 便携版 |
|---|---:|---:|
| 首轮可重演的新工况 | 240 | 14 |
| C34 源日志示例 | 8 | 8 |
| 第三组可切换四种负载条件的示例 | 8 | 8 |
| 各方向排名与换噪声统计 | 1,440 对 | 1,440 对 |

**自带数据。** 先按首页“下载示例日志”，或准备带列名 `time_s,reference,measurement,applied_input` 的 UTF-8 CSV。单位为秒、米、米、牛顿。也能直接读取本项目的普通轨迹表。时间为 0 至 11.98 s 的 600 行，可另带实控力为空的 12.00 s 终点。每 20 ms 一拍。测量填该拍实际到达值，未到达的启动段填零。实控力取限幅后值。再选实际固定延迟并导入。当前研究对象及参数范围见[方法协议](../docs/LOG_REPLAY_01_PROTOCOL.md)。

**有两份日志时。** 选好候选控制器，再用“导入候选复验 CSV”。参考和时间轴必须吻合。请核对实物是否满足初态、延迟、测量噪声、执行器和模型假设。界面可发现部分不相容，不能验证候选算法身份，也不能证明全部条件相同。对外部记录，预测差可同时含模型、负载和同步误差。选择别的控制器时不会把上一次配对直接套过去。

**只读检查。** 在本机项目根目录使用下述环境，执行 `& $py innovation/check_delivery.py --verify`。它核对本机回执、文件内容指纹及计数。仓库只带便携版时，归档和原始数据不会随 HTML 自动出现。

## 计算环境和运行次序

当前研究记录位于 `outputs/log-replay-01`、`outputs/log-replay-noise-02` 和 `outputs/log-compatibility-03`。运行前保留原始文件。完整重建在独立项目副本进行，需有原第九组归档、源 CSV、依赖和相关历史回执。生成入口会检查已有阶段，禁止用其他版本覆盖已登记记录。记录时间和运行用时不用于比较数值。演示和已有成绩核查无需重跑所有仿真。

本机主环境使用 Python 3.12.14、NumPy 2.5.4、SciPy 1.17.1。复核解释器为 Python 3.9.13。浏览器测试需要 Node、Playwright 和本地 Chrome。以下 PowerShell 片段均在项目根目录运行。

```powershell
$py = "$env:USERPROFILE/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe"
$env:PYTHONPATH = "$PWD/src;$PWD/outputs/science-deps;$PWD/outputs/chart-deps;$PWD/outputs/qp-deps;$PWD/scripts"
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
$env:PYTHONUTF8 = '1'
$env:NODE_PATH = "$env:USERPROFILE/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules"
function Invoke-IndependentReplayAudit {
    $saved = $env:PYTHONPATH
    try {
        $env:PYTHONPATH = $null
        & D:\anaconda\python.exe @args
        if ($LASTEXITCODE -ne 0) { throw '独立复核未通过' }
    } finally { $env:PYTHONPATH = $saved }
}
```

每个阶段确认成功再继续。首轮先完成第九组存档上的开发对照与测试，冻结预测方法后生成新输入。预测与评分分开，评分时才使用目标控制器的独立复验。

```powershell
& $py innovation/prepare_logs.py development
& $py innovation/forecast.py development --workers 10
& $py innovation/score.py development
Invoke-IndependentReplayAudit innovation/independent.py development --workers 8
& $py innovation/test_replay.py
& $py innovation/holdout.py freeze
& $py innovation/holdout.py simulate --workers 8
& $py innovation/prepare_logs.py fresh
& $py innovation/forecast.py fresh --workers 10
& $py innovation/score.py fresh
Invoke-IndependentReplayAudit innovation/independent.py fresh --workers 8
& $py innovation/diagnose_replay.py
```

独立计算换噪声结果和第三组工况核查。第三组原核查入口按首行整数零推断小数列类型，使用保留原物理检查和数值复算函数的勘误入口。第三组所有判断在解开配对标签之前保存。

```powershell
& $py innovation/noise_repeats.py simulate --workers 10
& $py innovation/noise_repeats.py score
Invoke-IndependentReplayAudit innovation/noise_audit.py
& $py innovation/compat_study.py simulate --workers 10
& $py innovation/compat_study.py score --workers 8
Invoke-IndependentReplayAudit innovation/compat_recheck.py
```

最后构建图表、打包页面并检查。研究回执只记录给定条件下的完成情况，不包含旧跟踪精度门槛。

```powershell
& $py innovation/repeat_evidence.py
& $py innovation/plots.py
& $py innovation/build_lab.py
node innovation/check_browser.cjs
& $py innovation/make_demo.py
& $py innovation/check_delivery.py
& $py innovation/check_delivery.py --verify
```

## 文件和复算边界

- `development` 与 `fresh` 下的 `signals` 只有四列白名单字段。`predictions` 中各 NPZ 按候选预设保存六种方式、600 拍、测量/请求/实控力三列，方式顺序见 `predictions.json`。`pairs.csv` 的输入指纹配对到原 CSV，分组与抽检结果单列。模型分解是复验后分析。
- 第二组 `repeat-1` 至 `repeat-6` 含独立重跑记录。页面用每组六条差序列的对称内积矩阵重算任意两次校正与剩余四次参照。第 1、2 次为预登记组合。
- 第三组 `signals` 使用随机编号，白名单日志对列在 `jobs.json`。判定保存在 `decisions.json`，标签在 `key.csv`，误判包含在 `summary.json`。独立核查由另一套离散化、频域卷积和逐块区间交集完成。
- 最新去重表为 [observed-after-compatibility.json](../outputs/log-compatibility-03/observed-after-compatibility.json)，含 8,830 个已见输入指纹。含历史输入、同物理工况新噪声及刻意改变负载的对照。后续新研究需另立协议和目录。
