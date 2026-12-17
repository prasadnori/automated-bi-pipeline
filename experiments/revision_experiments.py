"""Additional experiments for the IJCA revision.

Run from the repository root:
    python experiments/revision_experiments.py --repeats 30

Writes results/revision_experiments.json. All runtimes are wall-clock medians
from time.perf_counter() after warm-up runs. Runtime is not development effort.
"""
from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import tempfile
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from automated_bi.ingestion import DataIngestor  # noqa: E402
from automated_bi.profiling import DataProfiler, DataQualityProfiler  # noqa: E402
from automated_bi.transformation import FrequencyTable  # noqa: E402
from automated_bi.visualization import ChartMaker  # noqa: E402
from automated_bi.output import ReportWriter  # noqa: E402
from automated_bi.pipeline import AutomatedBIPipeline  # noqa: E402
from automated_bi.extensions.custom_profiler import MissingAndRangeProfiler  # noqa: E402

DATA = ROOT / "datasets"
DATASETS = {
    "EasyVisa": ("Visadataset.csv", "case_status"),
    "Wine Quality (red)": ("winequality_red.csv", "quality"),
    "Adult Census Income": ("adult_normalized.csv", "education"),
}
RULES = [
    # name, dataset, column, rule, id column
    ("R1: no_of_employees >= 0", "EasyVisa", "no_of_employees", {"min": 0}, "case_id"),
    ("R2: total sulfur dioxide <= 150", "Wine Quality (red)", "total sulfur dioxide", {"max": 150}, None),
    ("R3: capital_gain <= 99998", "Adult Census Income", "capital_gain", {"max": 99998}, None),
    ("R4: 17 <= age <= 90", "Adult Census Income", "age", {"min": 17, "max": 90}, None),
]


def timed(fn, warmups, repeats):
    result = fn()
    for _ in range(warmups):
        fn()
    samples = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000)
    return result, statistics.median(samples), samples


def ids_of(df, mask, id_col):
    rows = df.loc[mask]
    if id_col and id_col in rows.columns:
        return rows[id_col].astype(str).tolist()
    return rows.index.astype(str).tolist()


def framework_rule(df, column, rule, id_col):
    rep = MissingAndRangeProfiler(numeric_rules={column: rule}, record_id_column=id_col).profile(df)
    f = [x for x in rep["data_quality_findings"] if x["rule"] == "numeric_range"]
    return f[0]["record_ids"] if f else []


def pandas_rule(df, column, rule, id_col):
    v = pd.to_numeric(df[column], errors="coerce")
    m = pd.Series(False, index=df.index)
    if "min" in rule:
        m |= v < rule["min"]
    if "max" in rule:
        m |= v > rule["max"]
    return ids_of(df, m, id_col)


def pandera_rule(df, column, rule, id_col):
    import pandera.pandas as pa
    checks = []
    if "min" in rule:
        checks.append(pa.Check.ge(rule["min"]))
    if "max" in rule:
        checks.append(pa.Check.le(rule["max"]))
    schema = pa.DataFrameSchema({column: pa.Column(float, checks=checks, nullable=True)},
                                strict=False, coerce=True)
    try:
        schema.validate(df, lazy=True)
        return []
    except pa.errors.SchemaErrors as exc:
        fc = exc.failure_cases
        idx = {int(i) for i in fc.loc[fc["column"] == column, "index"] if pd.notna(i)}
        return ids_of(df, df.index.isin(idx), id_col)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeats", type=int, default=30)
    ap.add_argument("--warmups", type=int, default=2)
    ap.add_argument("--output", default=str(ROOT / "results" / "revision_experiments.json"))
    a = ap.parse_args()
    import pandera
    import matplotlib
    out = {"environment": {
        "python": sys.version.split()[0], "pandas": pd.__version__, "pandera": pandera.__version__,
        "matplotlib": matplotlib.__version__, "platform": platform.platform(),
        "processor": platform.processor() or "n/a", "repeats": a.repeats, "warmups": a.warmups}}
    frames = {k: pd.read_csv(DATA / f) for k, (f, _) in DATASETS.items()}

    # E1: dataset characteristics and correctness of profile counts against pandas
    e1 = []
    for name, df in frames.items():
        prof = DataQualityProfiler().profile(df)
        ref = {"rows": len(df), "missing": int(df.isna().sum().sum()), "dups": int(df.duplicated().sum())}
        e1.append({
            "dataset": name, "rows": prof["row_count"], "columns": prof["column_count"],
            "numeric_columns": int(df.select_dtypes("number").shape[1]),
            "categorical_columns": int(df.select_dtypes(exclude="number").shape[1]),
            "missing_cells": prof["missing_cells"],
            "missing_pct": round(100 * prof["missing_cells"] / df.size, 3),
            "duplicate_rows": prof["duplicate_rows"],
            "duplicate_pct": round(100 * prof["duplicate_rows"] / len(df), 3),
            "memory_mb": round(df.memory_usage(deep=True).sum() / 1e6, 2),
            "missing_by_column": {k: int(v) for k, v in df.isna().sum().items() if v},
            "matches_pandas_reference": (prof["row_count"], prof["missing_cells"], prof["duplicate_rows"])
            == (ref["rows"], ref["missing"], ref["dups"]),
        })
    out["E1_dataset_profiles"] = e1

    # E2: stage-level runtime of a full pipeline run
    e2 = []
    with tempfile.TemporaryDirectory() as tmp:
        for name, (fname, col) in DATASETS.items():
            path = DATA / fname
            ing, prof, tr, viz, wr = (DataIngestor(), DataQualityProfiler(), FrequencyTable(),
                                      ChartMaker(), ReportWriter())
            df = ing.read(path)
            p = prof.profile(df)
            freq = tr.transform(df, col)
            stages = {
                "ingestion": lambda: ing.read(path),
                "profiling": lambda: prof.profile(df),
                "transformation": lambda: tr.transform(df, col),
                "visualization": lambda: viz.create_bar_chart(freq, Path(tmp) / "c.png"),
                "output": lambda: (wr.write_json(p, Path(tmp) / "p.json"),
                                   freq.to_csv(Path(tmp) / "f.csv", index=False)),
            }
            reps = max(5, a.repeats // 3)
            row = {"dataset": name, "frequency_column": col}
            for s, fn in stages.items():
                row[s + "_ms"] = round(timed(fn, a.warmups, reps)[1], 2)
            pipe = AutomatedBIPipeline(profiler=DataQualityProfiler())
            row["end_to_end_ms"] = round(timed(lambda: pipe.run(path, col, tmp), 1, reps)[1], 2)
            row["frequency_categories"] = int(len(freq))
            e2.append(row)
    out["E2_stage_runtime"] = e2

    # E3: rule comparison (count, record-level agreement, runtime)
    e3 = []
    for rname, ds, column, rule, id_col in RULES:
        df = frames[ds]
        row = {"rule": rname, "dataset": ds}
        results = {}
        for label, fn in [("framework", framework_rule), ("pandas", pandas_rule), ("pandera", pandera_rule)]:
            res, med, _ = timed(lambda: fn(df, column, rule, id_col), a.warmups, a.repeats)
            results[label] = set(res)
            row[label + "_count"] = len(res)
            row[label + "_median_ms"] = round(med, 3)
        row["record_sets_match"] = results["framework"] == results["pandas"] == results["pandera"]
        e3.append(row)
    out["E3_rule_comparison"] = e3

    # E4: where framework time goes (R1 on EasyVisa)
    df = frames["EasyVisa"]
    parts = {
        "base_profile (shape, types, missing by column)": lambda: DataProfiler().profile(df),
        "missing-cell total": lambda: int(df.isna().sum().sum()),
        "duplicate-row check": lambda: int(df.duplicated().sum()),
        "range rule only": lambda: pandas_rule(df, "no_of_employees", {"min": 0}, "case_id"),
        "full extended profile": lambda: MissingAndRangeProfiler(
            numeric_rules={"no_of_employees": {"min": 0}}, record_id_column="case_id").profile(df),
    }
    out["E4_framework_breakdown_ms"] = {k: round(timed(f, a.warmups, a.repeats)[1], 3) for k, f in parts.items()}

    # E5: scaling with row count (R1, EasyVisa replicated)
    e5 = []
    for factor in [1, 2, 4, 8, 16]:
        big = pd.concat([df] * factor, ignore_index=True)
        big["case_id"] = big["case_id"] + "_" + (big.index // len(df)).astype(str)
        reps = max(7, a.repeats // factor)
        row = {"factor": factor, "rows": len(big)}
        for label, fn in [("framework", framework_rule), ("pandas", pandas_rule), ("pandera", pandera_rule)]:
            res, med, _ = timed(lambda: fn(big, "no_of_employees", {"min": 0}, "case_id"), 1, reps)
            row[label + "_count"] = len(res)
            row[label + "_median_ms"] = round(med, 3)
        e5.append(row)
    out["E5_scaling"] = e5

    # E6: size of each component (non-blank, non-comment lines)
    def loc(p):
        n = 0
        for line in Path(p).read_text().splitlines():
            s = line.strip()
            if s and not s.startswith("#"):
                n += 1
        return n
    src = ROOT / "src" / "automated_bi"
    out["E6_component_loc"] = {
        "DataIngestor (ingestion.py)": loc(src / "ingestion.py"),
        "DataProfiler + DataQualityProfiler (profiling.py)": loc(src / "profiling.py"),
        "FrequencyTable (transformation.py)": loc(src / "transformation.py"),
        "ChartMaker (visualization.py)": loc(src / "visualization.py"),
        "ReportWriter (output.py)": loc(src / "output.py"),
        "AutomatedBIPipeline (pipeline.py)": loc(src / "pipeline.py"),
        "MissingAndRangeProfiler (extensions/custom_profiler.py)": loc(src / "extensions" / "custom_profiler.py"),
    }

    Path(a.output).parent.mkdir(parents=True, exist_ok=True)
    Path(a.output).write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
