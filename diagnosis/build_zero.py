"""Build a standalone zero-reference experiment and publish the verified data subset."""
from pathlib import Path
import csv
import hashlib
import json

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "outputs/log-zero-06"
PUBLIC = ROOT / "reports/log-zero-06"
PAGE = ROOT / "examples/log-zero.html"
DEMOS = [
    (214, "ar80", "bias", 0, "真实零偏", "目标测量恒加 2 mm。重复动态实验将它判为漂移。前后零点读数和动态记录都支持恒定零偏。"),
    (214, "ar80", "normal", 1, "零位放错", "传感器正常，夹具偏离 2 mm。静止记录与上一例逐点相同。动态记录不支持这次静止报警。"),
    (214, "ar80", "drift", 0, "线性漂移", "动态测量从无偏逐渐漂移至 4 mm。它的平均偏差与恒定 2 mm 相同，前后零点读数不同。"),
    (214, "ar80", "load", 0, "负载变化", "负载幅值改变 0.02 N，传感器未变。静止测量没有提供负载信息，重复动态实验才检出变化。"),
    (214, "ar80", "normal", 0, "正常对照", "传感器与夹具都没有偏移。与零位放错的示例共用同一对动态日志。"),
    (3, "ar80", "bias", 0, "复核漏检", "目标测量恒减 2 mm。静止方法正确检出，动态证据未越过复核门槛，因此复核方法漏检。"),
    (6, "white", "normal", 1, "复核误报", "传感器正常，夹具偏离 2 mm。动态证据碰巧同向且足够强，两种静止方法均误报。"),
    (213, "ar80", "drift", 0, "漂移误判", "目标从零逐渐漂移至 −4 mm。静止分数偏向恒定零偏，动态复核也未能正确归因。"),
]


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def table(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def verify(base, files):
    for k, expected in files.items():
        if sha(base / k) != expected:
            raise ValueError("Changed evidence " + k)


def render():
    tables = [table(OUT / name) for name in ("pairs.csv", "fixture.csv")]
    demo, logs = [], {}
    for index, noise, truth, stress, name, description in DEMOS:
        row, = [r for r in tables[stress] if (r["index"],r["noise"],r["truth"]) == (str(index),noise,truth)]
        keys = []
        for field in ("a","b","z","a2","b2"):
            fn = ("static" if field == "z" else "signals") + "/" + row[field] + ".csv"
            if fn not in logs:
                logs[fn] = (OUT / fn).read_text(encoding="utf-8-sig")
            keys.append(fn)
        demo.append(dict(index=index, noise=noise, name=name, note=description,
                         keys=keys, lag=int(row["delay"]), stress=stress))
    assert demo[0]["keys"][2] == demo[1]["keys"][2]
    assert demo[1]["keys"][:2] == demo[4]["keys"][:2]
    pool = table(OUT / "groups.csv")
    stats = {}
    for noise in ("white", "ar80"):
        data = {}
        for method in ("repeat24", "zero6", "zero24", "guard24"):
            h = {r["state"]: int(r["correct"]) for r in pool if r["noise"] == noise and r["method"] == method}
            data[method] = [h["bias"],h["drift"],h["load"],240-h["normal"],240-h["fixture"]]
        stats[noise] = data
    payload = dict(demo=demo, logs=logs, stats=stats, upper=read(OUT / "frozen.json")["cuts"]["U"])
    raw = json.dumps(payload, separators=(",", ":"), allow_nan=False, ensure_ascii=False).replace("<", "\\u003c")
    template = (HERE / "zero_template.html").read_text(encoding="utf-8")
    for tag, content in (("%%WEAK%%", (HERE / "weak_browser.js").read_text(encoding="utf-8")),
                         ("%%ZERO%%", (HERE / "zero_browser.js").read_text(encoding="utf-8")),
                         ("%%DATA%%", raw)):
        assert template.count(tag) == 1
        template = template.replace(tag, content)
    PAGE.write_bytes(template.encode("utf-8"))
    return demo


def main():
    audit = read(OUT / "check.json")
    browser = read(OUT / "browser-model.json")
    assert audit["passed"] and browser["passed"]
    verify(ROOT, read(OUT / "frozen.json")["files"])
    verify(ROOT, read(OUT / "runs.json")["files"])
    verify(OUT, audit["files"])
    verify(OUT, browser["files"])
    for name in ("weak", "zero"):
        assert sha(HERE / (name + "_browser.js")) == browser[name]
    demo = render()
    PUBLIC.mkdir(parents=True, exist_ok=True)
    hashes = {}
    for name in ("pairs", "groups", "errors", "fixture", "offsets"):
        src = OUT / (name + ".csv")
        dest = PUBLIC / src.name
        if not dest.exists():
            dest.write_bytes(src.read_bytes())
        assert sha(src) == sha(dest)
        hashes[src.name] = sha(dest)
    receipt = dict(frozen_sha256=sha(OUT / "frozen.json"), predictions_sha256=sha(OUT / "decisions.json"),
                   observed_sha256=sha(OUT / "observed.json"), audit_sha256=sha(OUT / "check.json"),
                   audit={k:v for k,v in audit.items() if k != "files"}, csv_sha256=hashes,
                   page_sha256=sha(PAGE), examples=demo, browser=browser)
    (PUBLIC / "checks.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(PAGE.name, PAGE.stat().st_size, "bytes", sha(PAGE))


if __name__ == "__main__":
    main()
