import { useState } from "react";
import type { Item } from "./api";

function Bar({value, label}: {value:number;label:string}) {
  return <div className="bar-track" role="img" aria-label={label}><span style={{width:`${Math.max(0,Math.min(100,value*100))}%`}} /></div>;
}

export default function DashboardPanels({data}:{data:Item}) {
  const available=Object.keys(data.score_distributions||{});
  const [metric,setMetric]=useState("");
  const selected=available.includes(metric)?metric:available[0];
  const buckets=selected?data.score_distributions[selected]:null;
  const latency=data.latency_percentiles_ms;
  return <div className="analytics-grid">
    <section><h2>Model comparison</h2>{data.model_comparison.length?<div className="chart-list">{data.model_comparison.map((row:Item)=><div className="chart-row" key={row.model+row.parameters+row.dataset_version_id+row.metric_id+row.metric_version}><div><code>{row.model}</code><span>{row.metric_id} · {row.parameters} · dataset {row.dataset_version_id.slice(0,8)} · n={row.count}</span></div><Bar value={row.mean} label={`${row.metric_id} mean ${row.mean.toFixed(2)}`}/><strong>{row.mean.toFixed(2)}</strong></div>)}</div>:<p className="empty-small">No scored model results yet.</p>}</section>
    <section><h2>Score distribution</h2>{buckets?<><select aria-label="Distribution metric" value={selected} onChange={e=>setMetric(e.target.value)}>{available.map(x=><option value={x} key={x}>{x}</option>)}</select><div className="histogram">{buckets.map((count:number,index:number)=><div key={index}><div className="histogram-bar" style={{height:`${Math.max(3,(count/Math.max(...buckets,1))*100)}%`}} title={`${count} scores`}/><span>{index===4?"1.0":(index/4).toFixed(2)}</span><small>{count}</small></div>)}</div><p className="hint">Scores are grouped into five equal intervals; the final bucket includes 1.0.</p></>:<p className="empty-small">No scored results yet.</p>}</section>
    <section><h2>Latency percentiles</h2>{latency.count?<><p className="hint">Observed requests: {latency.count}</p>{(["p50","p95","p99"] as const).map(key=><div className="latency-row" key={key}><span>{key.toUpperCase()}</span><Bar value={(latency[key]||0)/(latency.p99||1)} label={`${key} latency ${Math.round(latency[key])} milliseconds`}/><strong>{Math.round(latency[key])} ms</strong></div>)}</>:<p className="empty-small">No measured provider latency yet.</p>}</section>
    <section><h2>Pass / fail</h2>{data.pass_fail.pass+data.pass_fail.fail+data.pass_fail.unknown?<><div className="breakdown"><span className="pass" style={{flex:data.pass_fail.pass}}/><span className="fail" style={{flex:data.pass_fail.fail}}/><span className="unknown" style={{flex:data.pass_fail.unknown}}/></div><p className="hint">Pass {data.pass_fail.pass} · Fail {data.pass_fail.fail} · Unclassified {data.pass_fail.unknown}</p></>:<p className="empty-small">No evaluated cases yet.</p>}</section>
    <section><h2>Performance over time</h2>{data.run_performance.length?<div className="chart-list">{data.run_performance.map((row:Item)=><div className="chart-row" key={row.run_id}><div><code>{row.run_id.slice(0,8)}</code><span>{new Date(row.created_at).toLocaleDateString()} · dataset {row.dataset_version_id.slice(0,8)} · n={row.count}</span></div><Bar value={row.mean_exact_match} label={`Exact match mean ${row.mean_exact_match.toFixed(2)}`}/><strong>{row.mean_exact_match.toFixed(2)}</strong></div>)}</div>:<p className="empty-small">No exact-match history yet.</p>}</section>
    <section><h2>Per-category performance</h2>{data.category_performance.length?<div className="chart-list">{data.category_performance.map((row:Item)=><div className="chart-row" key={row.category}><div><span>{row.category} · n={row.count}</span></div><Bar value={row.mean_exact_match} label={`${row.category} exact match mean ${row.mean_exact_match.toFixed(2)}`}/><strong>{row.mean_exact_match.toFixed(2)}</strong></div>)}</div>:<p className="empty-small">No categories with exact-match scores yet.</p>}</section>
  </div>;
}
