"""Export public evidence and a self-contained, locally computed diagnosis tool."""
from pathlib import Path
import csv
import hashlib
import json

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "outputs/log-weak-05"
CAL = OUT / "calibration"
TEST = OUT / "validation"
PAGE = ROOT / "examples/log-weak.html"
PUBLIC = ROOT / "reports/log-weak-05"
EXAMPLES = (
    (203, "ar80", "load", "复测检出 · #203", "相关噪声下的负载变化", "注入 0.02 N 负载差。",
     "判对了。首次未报警，复测之后才检出负载变化。"),
    (0, "ar80", "normal", "避免误报 · #000", "相关噪声下的正常对照", "两条日志的负载完全相同。",
     "这组没有注入异常。原规则会把相关噪声判为负载变化，校正后未报警。"),
    (0, "ar80", "bias", "复测仍漏检 · #000", "相关噪声下的微小零偏", "目标传感器有 2 mm 恒定零偏。",
     "漏检。合并后零偏成为最合适的异常解释，但分数仍未超过报警线。"),
    (111, "ar80", "normal", "复测误报 · #111", "相关噪声下的正常对照", "目标没有注入异常。",
     "误报。两次合并后把正常对照判为负载变化，说明追加复测也会带来新错误。"),
    (73, "ar80", "bias", "归因错误 · #073", "零偏被误认为负载变化", "目标传感器有 2 mm 恒定零偏。",
     "原因判错。合并后虽然报警，却把传感器零偏判成了负载变化。"),
    (0, "white", "bias", "首次检出 · #000", "白噪声下的微小零偏", "与第三个示例共用同一物理工况。",
     "首次就检出 2 mm 零偏。切换到相关噪声下同一工况的零偏示例，查看差异。")
)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def table(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def verify(files):
    for key, expected in files.items():
        if sha(ROOT / key) != expected:
            raise ValueError("Changed evidence " + key)


def render(cut):
    pairs, groups = table(TEST / "pairs.csv"), table(TEST / "groups.csv")
    examples = []
    for i, noise, truth, title, label, detail, note in EXAMPLES:
        row, = [r for r in pairs if (r["index"], r["noise"], r["truth"]) == (str(i), noise, truth)]
        logs = [(TEST / "signals" / (row[k] + ".csv")).read_text(encoding="utf-8-sig")
                for k in ("a", "b", "a2", "b2")]
        examples.append(dict(title=title, tag=row["b"], label=label, description=detail,
                             note=note, lag=int(row["delay"]), logs=logs))
    stats = []
    for method, name in (("legacy", "原规则"), ("raw", "统一阈值"), ("single", "校正单次"),
                         ("uniform_expected", "均匀复测期望"), ("selective", "选择复测"),
                         ("all_negative", "未报警全复测")):
        data = {(r["noise"], r["truth"]): r for r in groups if r["method"] == method}
        stats.append([name, float(data["white", "normal"]["false_alarm"]),
                      float(data["ar80", "normal"]["false_alarm"]),
                      float(data["both", "weak"]["correct"]), float(data["both", "all"]["repeats"])])
    payload = json.dumps(dict(examples=examples, cut=cut, stats=stats), separators=(",", ":"),
                         ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    js = (HERE / "weak_browser.js").read_text(encoding="utf-8")
    html = (HERE / "weak_template.html").read_text(encoding="utf-8")
    assert html.count("%%ENGINE%%") == html.count("%%DATA%%") == 1
    PAGE.write_bytes(html.replace("%%ENGINE%%", js).replace("%%DATA%%", payload).encode())
    return [v["tag"] for v in examples]


def main():
    for folder in (CAL, TEST):
        audit = read(folder / "check.json")
        assert audit["passed"]
        verify(audit["files"])
        verify(read(folder / "runs.json")["files"])
    verify(read(OUT / "frozen.json")["files"])
    summary = read(OUT / "summary.json")
    verify(summary["files"])
    lock = read(OUT / "thresholds.json")
    engine = read(OUT / "browser-model.json")
    assert engine["verified"] and engine["script"] == sha(HERE / "weak_browser.js")
    assert all(sha(OUT / k / "pairs.csv") == v for k, v in engine["files"].items())
    ids = render(lock["thresholds"])
    PUBLIC.mkdir(exist_ok=True, parents=True)
    hashes = {}
    for name, src in (("calibration", CAL / "pairs.csv"), ("pairs", TEST / "pairs.csv"),
                      ("groups", TEST / "groups.csv"), ("errors", TEST / "errors.csv")):
        dest = PUBLIC / (name + ".csv")
        if not dest.exists():
            dest.write_bytes(src.read_bytes())
        assert sha(dest) == sha(src)
        hashes[dest.name] = sha(dest)
    checks = {folder.name: {k: v for k, v in read(folder / "check.json").items() if k != "files"}
              for folder in (CAL, TEST)}
    receipt = dict(freeze_sha256=sha(OUT / "frozen.json"), thresholds_sha256=sha(OUT / "thresholds.json"),
                   thresholds=lock["thresholds"], calibration_order_stats=lock["stats"], checks=checks,
                   results={k: v for k, v in summary.items() if k != "files"}, page_sha256=sha(PAGE),
                   example_ids=ids, browser_calculation=engine, csv_sha256=hashes)
    (PUBLIC / "checks.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print("Standalone page", PAGE.stat().st_size, "bytes", sha(PAGE), ids)


if __name__ == "__main__":
    main()
