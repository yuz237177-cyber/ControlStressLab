"""Build the offline diagnosis explorer from one scored, labelled table.

The page displays the original method verdicts. The residuals belong to the
estimated-mass fit, including while browsing the nominal-mass baseline.
"""
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import re


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PAIRS = ROOT / "outputs/log-diagnosis-04/pairs.csv"
REPORT = ROOT / "examples/log-diagnosis.html"
CLASSES = ("normal", "bias", "delay", "load", "friction")
STAGES = ("normal",) + tuple(
    f"{cause}_{size}" for cause in CLASSES[1:] for size in ("small", "large")
)
METHODS = ("gated", "profile", "nominal")
RESIDUALS = tuple(f"{cause}_mm" for cause in CLASSES)
FIELDS = ("index", "stage", "truth", "declared", "source", "target", "gate", "mass",
          *RESIDUALS, "gain", *METHODS)
EXTRAS = ("nominal_gain", "offset_mm", "lag_fit", "delta_force_N", "onset_fit",
          "width_fit", "extra_damping")
INPUTS = 240


def read_pairs(data):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    header = reader.fieldnames or []
    if not set(FIELDS).issubset(header) or len(set(header)) != len(header):
        raise ValueError("Incorrect or duplicate column names in pairs.csv")
    extras = tuple(name for name in EXTRAS if name in header)
    rows = {}
    for raw in reader:
        try:
            record = {k: raw[k] for k in (*FIELDS, *extras)}
            for k in ("index", "declared", "gate"):
                record[k] = int(record[k])
            for k in ("mass", *RESIDUALS, "gain", *extras):
                record[k] = float(record[k])
                if not math.isfinite(record[k]):
                    raise ValueError("Non-finite " + k)
            stage = record["stage"]
            key = (record["index"], stage)
            if key in rows or stage not in STAGES or record["index"] not in range(INPUTS):
                raise ValueError("Invalid or duplicate case")
            if record["truth"] != stage.split("_")[0]:
                raise ValueError("Stage does not match reference label")
            if any(record[k] not in CLASSES for k in METHODS):
                raise ValueError("Invalid method label")
            if record["declared"] not in range(6) or record["gate"] not in (0, 1):
                raise ValueError("Invalid declared delay or gate")
            if not all(re.fullmatch(r"[0-9]{4}", record[k]) for k in ("source", "target")):
                raise ValueError("Expected four-digit log identifiers")
            if any(record[k] < 0 for k in RESIDUALS) or record["mass"] <= 0:
                raise ValueError("Invalid mass or RMS residual")
            rows[key] = record
        except (KeyError, ValueError, TypeError) as exc:
            raise ValueError(f"Invalid pairs.csv line {reader.line_num}: {exc}") from exc
    if len(rows) != INPUTS * len(STAGES):
        raise ValueError("Expected all nine conditions for each physical input")
    return [rows[i, stage] for i in range(INPUTS) for stage in STAGES]


def render(data):
    rows = read_pairs(data)
    template = (HERE / "diagnosis_template.html").read_text(encoding="utf-8")
    if template.count("%%DATA%%") != 1:
        raise ValueError("Expected one embedded report data block")
    payload = dict(rows=rows, classes=CLASSES, stages=STAGES, methods=METHODS, fields=list(rows[0]),
                   sha256=hashlib.sha256(data).hexdigest())
    packed = json.dumps(payload, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    page = template.replace("%%DATA%%", packed).encode("utf-8")
    if len(page) > 3_000_000:
        raise ValueError("Portable report exceeds size budget")
    return page


def main():
    content = render(PAIRS.read_bytes())
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_bytes(content)
    print(REPORT.relative_to(ROOT), len(content), "bytes", hashlib.sha256(content).hexdigest())


if __name__ == "__main__":
    main()
