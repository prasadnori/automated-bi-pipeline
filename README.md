# Automated BI Pipeline: Reproducible Research Package

This repository contains a Python prototype for reusable exploratory data analysis (EDA) and business-intelligence-style dashboard output. It separates ingestion, profiling, transformation, visualization, and output, and allows a custom profiler to be injected into the pipeline.

## What is included

- `src/automated_bi/`: pipeline components and the custom data-quality profiler extension.
- `tests/`: automated tests for the pipeline, extension behavior, datasets, and dashboard.
- `datasets/winequality_red.csv`: red Wine Quality dataset used for the dashboard example.
- `datasets/Visadataset.csv`: EasyVisa dataset (25,480 rows) used for the data-quality rule experiments.
- `datasets/adult_normalized.csv`: UCI Adult Census Income training data (32,561 rows) with `?` markers replaced by missing values.
- `datasets/second_dataset.csv`: small synthetic fixture used to test mixed column types, missing values, and extension behavior. It is a test fixture, not an independent real-world benchmark.
- `experiments/revision_experiments.py`: regenerates every result reported in Section 5 of the IJCA paper and writes `results/revision_experiments.json`.
- `experiments/compare_quality_check.py`: correctness and runtime comparison for one non-negative employee-count rule.
- `experiments/DEVELOPMENT_EFFORT_PROTOCOL.md`: protocol for a future development-effort study. Its results table is intentionally unfilled; no development-effort result is claimed.
- `dashboard.py` and `interactive_dashboard.py`: static and interactive dashboard generators.
- `results/wine_quality_dashboard.html`: example interactive dashboard output.

## Requirements and setup

Use Python 3.10 or later.

```bash
python -m venv .venv
source .venv/bin/activate        # macOS/Linux
# .venv\Scripts\activate     # Windows
python -m pip install -r requirements.txt
```

## Run the pipeline

```bash
python run_pipeline.py datasets/second_dataset.csv --column department --quality
```

Example using the Wine Quality data:

```bash
python run_pipeline.py datasets/winequality_red.csv --column quality --quality --rule-column quality --min 0 --max 10
```

## Generate dashboards

```bash
python dashboard.py datasets/second_dataset.csv --bar-column department
python interactive_dashboard.py datasets/winequality_red.csv --category quality --measure alcohol --output results/wine_quality_dashboard.html
```

Open `results/wine_quality_dashboard.html` in a browser. The interactive dashboard loads Plotly from a CDN, so an internet connection is needed for its interactive charts. The dashboard summarizes records, columns, missing values, and duplicates, and provides category charts and numeric distributions. Category selections can filter the linked charts; use Reset filters to clear selections.

## Run tests

From the repository root:

```bash
pytest -q
```

Record the Python version and test output when reproducing results. Tests establish the behavior covered by the test suite; they do not by themselves establish production readiness, scalability, or general performance.

## Runtime comparison

The comparison script checks one custom rule (`no_of_employees >= 0`) across the framework, pandas, and Pandera. It expects an EasyVisa CSV with a `no_of_employees` column:

```bash
python experiments/compare_quality_check.py /path/to/Visadataset.csv --repeats 30
```

The script verifies matching flagged record IDs and measures runtime. In the revised IJCA paper (rule R1, 25,480 rows), all three approaches identified the same 33 records; median runtimes were 16.14 ms for the framework, 0.21 ms for pandas and 5.57 ms for Pandera. Timings vary by machine. Direct pandas was fastest in this single-rule test. Runtime is not development effort.

## Reproducing the paper results

All three datasets used in the paper (EasyVisa, Wine Quality red, Adult Census Income) are included in `datasets/`. From the repository root:

```bash
python -m pip install -r requirements.txt
python experiments/revision_experiments.py --repeats 30
```

The script runs five experiments and writes `results/revision_experiments.json`:

- E1: profile counts (rows, missing cells, duplicate rows) checked against independent pandas calculations;
- E2: median runtime of each pipeline stage on each dataset;
- E3: four range rules run through the framework, pandas and Pandera, with record-level agreement;
- E4: time breakdown of the framework's extended profile;
- E5: runtime growth as EasyVisa is replicated up to 16 times (407,680 rows).

Results in the paper were produced with Python 3.13, pandas 2.3.3, Pandera 0.37.0 and Matplotlib 3.11 on a two-core Linux x86-64 machine. Flagged-record counts should match exactly; runtimes will differ on other machines. The Adult missing-value counts depend on replacing `?` markers with missing values, which has already been done in `adult_normalized.csv`.

## Development-effort study

No controlled development-effort results are reported. `experiments/DEVELOPMENT_EFFORT_PROTOCOL.md` describes a proposed procedure; its `TBD` fields are intentionally unfilled. Do not treat runtime results as evidence of reduced coding effort.

## Scope

This is a research prototype for structured tabular data. The current evaluation does not establish distributed processing, production-scale throughput, or superiority over dedicated EDA tools. Claims should be limited to the tested component structure, extension behavior, datasets, and checks.
