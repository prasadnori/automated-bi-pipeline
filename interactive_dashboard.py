"""Create an interactive, dataset-generic browser dashboard from a CSV file.

The page shows four linked views:
  1. records by a categorical column (bar chart),
  2. share of records by that column (pie chart),
  3. distribution of a numeric measure (histogram),
  4. average of the measure by category (bar chart),
together with total records, columns, missing cells and duplicate rows.
Clicking a category in the bar or pie chart filters the other views;
"Reset filters" clears the selection. Plotly is loaded from a CDN, so an
internet connection is needed to render the charts.
"""
import argparse
import html
import json
from pathlib import Path

import pandas as pd

ID_LIKE = {"case_id", "id", "record_id"}


def choose_category(data, preferred=None):
    """Return the preferred column if present, else the first text column, else
    a numeric column with few distinct values, else the first column."""
    if preferred:
        if preferred not in data.columns:
            raise KeyError(f"Category column not found: {preferred}")
        return preferred
    text_cols = [c for c in data.select_dtypes(include=["object", "category", "bool"]).columns
                 if c.lower() not in ID_LIKE]
    if text_cols:
        return text_cols[0]
    low_card = [c for c in data.columns if data[c].nunique(dropna=True) <= 20]
    return low_card[0] if low_card else data.columns[0]


def choose_measure(data, category, preferred=None):
    """Return the preferred numeric column if present, else the first numeric
    column other than the category, else None."""
    if preferred:
        if preferred not in data.columns:
            raise KeyError(f"Measure column not found: {preferred}")
        return preferred
    numeric = [c for c in data.select_dtypes(include="number").columns if c != category]
    return numeric[0] if numeric else None


STYLE = """
*{box-sizing:border-box} body{margin:0;background:#f4f6f9;color:#202b3c;font-family:Arial,Helvetica,sans-serif}
header{padding:24px 30px;background:#172b4d;color:white}header h1{margin:0 0 7px;font-size:26px}header p{margin:0;color:#dce6f5}
main{max-width:1440px;margin:22px auto;padding:0 18px}.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:12px;margin-bottom:18px}
.metric{background:#fff;border:1px solid #e0e6ef;border-radius:10px;padding:16px;box-shadow:0 2px 8px #172b4d0a}
.metric span{display:block;font-size:12px;color:#69778b;margin-bottom:8px}.metric strong{font-size:24px}
.toolbar{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:16px;background:#fff;padding:14px;border:1px solid #e0e6ef;border-radius:10px}
button{border:0;border-radius:7px;padding:10px 15px;background:#1769aa;color:white;font-weight:600;cursor:pointer}button:hover{background:#10558d}
#filter-status{color:#56657a;font-size:14px}.charts{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
.chart{background:white;border:1px solid #e0e6ef;border-radius:12px;padding:8px;box-shadow:0 2px 8px #172b4d0a;min-width:0}
.chart > div{width:100%;height:390px}footer{padding:20px 0;color:#657286;font-size:12px}
@media(max-width:760px){header{padding:20px}main{padding:0 8px}.charts{grid-template-columns:1fr}.chart > div{height:350px}.metric strong{font-size:20px}}
"""

SCRIPT = """
const COLORS = {blue:'#2878b5',orange:'#f28e2b',green:'#2ca25f'};
let activeFilter = null;
function val(row,col){const v=row[col];return v===null||v===undefined||v===''?'(Missing)':String(v)}
function rowsNow(){return activeFilter?ALL_ROWS.filter(r=>val(r,activeFilter.column)===activeFilter.value):ALL_ROWS}
function counts(rows,col,limit=15){const m=new Map();rows.forEach(r=>{const k=val(r,col);m.set(k,(m.get(k)||0)+1)});return [...m.entries()].sort((a,b)=>b[1]-a[1]).slice(0,limit)}
function layout(title){return {title:{text:title,font:{size:16}},margin:{l:60,r:20,t:55,b:65},paper_bgcolor:'#fff',plot_bgcolor:'#fff',font:{family:'Arial,sans-serif',color:'#27364b'},autosize:true}}
function toggleFilter(col,value){if(activeFilter&&activeFilter.column===col&&activeFilter.value===value)activeFilter=null;else activeFilter={column:col,value};render()}
function render(){
 const rows=rowsNow();
 document.getElementById('filter-status').textContent=activeFilter?`Filtered: ${activeFilter.column} = ${activeFilter.value} · ${rows.length.toLocaleString()} records. Click the selection again or reset to clear.`:`Showing all ${rows.length.toLocaleString()} records.`;
 const c=counts(rows,CONFIG.category);
 const cBar=[...c].reverse();
 Plotly.react('bar-chart',[{type:'bar',orientation:'h',x:cBar.map(x=>x[1]),y:cBar.map(x=>x[0]),
   marker:{color:cBar.map(x=>activeFilter&&activeFilter.value===x[0]?COLORS.orange:COLORS.blue)},
   hovertemplate:`${CONFIG.category}: %{y}<br>Records: %{x:,}<extra>Click to filter</extra>`}],
   {...layout(`Records by ${CONFIG.category}`),xaxis:{title:'Records'},yaxis:{title:CONFIG.category,automargin:true,type:'category'}},{responsive:true,displaylogo:false});
 Plotly.react('pie-chart',[{type:'pie',labels:c.map(x=>x[0]),values:c.map(x=>x[1]),textinfo:'percent',textposition:'inside',sort:false,
   marker:{line:{color:'#fff',width:2}},hovertemplate:'%{label}<br>%{value:,} records<br>%{percent}<extra>Click to filter</extra>'}],
   {...layout(`Share of records by ${CONFIG.category}`),showlegend:true,legend:{orientation:'h',y:-0.18},margin:{l:20,r:20,t:55,b:70}},{responsive:true,displaylogo:false});
 if(CONFIG.measure){
   const nums=rows.map(r=>Number(r[CONFIG.measure])).filter(Number.isFinite);
   Plotly.react('hist-chart',[{type:'histogram',x:nums,nbinsx:25,marker:{color:COLORS.green},hovertemplate:`${CONFIG.measure}: %{x}<br>Records: %{y}<extra></extra>`}],
   {...layout(`Distribution of ${CONFIG.measure}`),xaxis:{title:CONFIG.measure},yaxis:{title:'Records'}},{responsive:true,displaylogo:false});
   const groups=new Map();
   rows.forEach(r=>{const k=val(r,CONFIG.category),v=Number(r[CONFIG.measure]);if(Number.isFinite(v)){if(!groups.has(k))groups.set(k,[]);groups.get(k).push(v)}});
   const g=[...groups.entries()].map(([k,v])=>[k,v.reduce((a,b)=>a+b,0)/v.length,v.length]).sort((a,b)=>a[0].localeCompare(b[0],undefined,{numeric:true})).slice(0,20);
   Plotly.react('measure-chart',[{type:'bar',x:g.map(x=>x[0]),y:g.map(x=>x[1]),customdata:g.map(x=>x[2]),marker:{color:COLORS.orange},
     hovertemplate:`${CONFIG.category}: %{x}<br>Average ${CONFIG.measure}: %{y:.3f}<br>Records: %{customdata}<extra></extra>`}],
   {...layout(`Average ${CONFIG.measure} by ${CONFIG.category}`),xaxis:{title:CONFIG.category,type:'category'},yaxis:{title:`Average ${CONFIG.measure}`}},{responsive:true,displaylogo:false});
 } else {
   Plotly.react('hist-chart',[],layout('No numeric column available'),{responsive:true,displaylogo:false});
   Plotly.react('measure-chart',[],layout('No numeric column available'),{responsive:true,displaylogo:false});
 }
}
render();
document.getElementById('bar-chart').on('plotly_click',e=>{if(e.points&&e.points[0])toggleFilter(CONFIG.category,String(e.points[0].y))});
document.getElementById('pie-chart').on('plotly_click',e=>{if(e.points&&e.points[0])toggleFilter(CONFIG.category,String(e.points[0].label))});
document.getElementById('reset-filters').addEventListener('click',()=>{activeFilter=null;render()});
"""


def build_dashboard(csv_path, output_path, category=None, measure=None):
    """Write an interactive HTML dashboard for any tabular CSV and return its path."""
    csv_path = Path(csv_path)
    data = pd.read_csv(csv_path)
    if data.empty:
        raise ValueError("The input CSV has no rows.")
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    cat = choose_category(data, category)
    meas = choose_measure(data, cat, measure)

    clean = data.astype(object).where(pd.notna(data), None)
    records_json = json.dumps(clean.to_dict(orient="records"), default=str).replace("</", "<\\/")
    config_json = json.dumps({"category": cat, "measure": meas, "dataset": csv_path.name}).replace("</", "<\\/")

    total = len(data)
    metrics = [
        ("Total records", f"{total:,}"),
        ("Columns", f"{len(data.columns):,}"),
        ("Missing cells", f"{int(data.isna().sum().sum()):,}"),
        ("Duplicate rows", f"{int(data.duplicated().sum()):,}"),
    ]
    metric_html = "".join(f'<div class="metric"><span>{label}</span><strong>{value}</strong></div>'
                          for label, value in metrics)

    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Dataset Analytics Dashboard</title>
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<style>{STYLE}</style></head><body>
<header><h1>Dataset Analytics Dashboard</h1><p>Dataset: {html.escape(csv_path.name)} · Click a category in the bar or pie chart to filter all charts; use Reset filters to clear.</p></header>
<main><section class="metrics">{metric_html}</section>
<section class="toolbar"><button id="reset-filters">Reset filters</button><span id="filter-status">Showing all {total:,} records.</span></section>
<section class="charts">
<div class="chart"><div id="bar-chart"></div></div>
<div class="chart"><div id="pie-chart"></div></div>
<div class="chart"><div id="hist-chart"></div></div>
<div class="chart"><div id="measure-chart"></div></div>
</section>
<footer>Charts are generated from the selected dataset's columns. Numerical distributions show distributions, not time trends. Review data quality and context before drawing conclusions.</footer>
</main>
<script>
const ALL_ROWS = {records_json};
const CONFIG = {config_json};
{SCRIPT}
</script></body></html>"""
    output_path.write_text(page, encoding="utf-8")
    return output_path


def main():
    parser = argparse.ArgumentParser(description="Create an interactive browser dashboard from a CSV.")
    parser.add_argument("csv", help="Input CSV path")
    parser.add_argument("--output", default="results/dashboard.html", help="HTML output path")
    parser.add_argument("--category", default=None, help="Categorical column for the bar and pie charts")
    parser.add_argument("--measure", default=None, help="Numeric column for the histogram and averages")
    args = parser.parse_args()
    result = build_dashboard(args.csv, args.output, args.category, args.measure)
    print(f"Interactive dashboard created: {result}")


if __name__ == "__main__":
    main()
