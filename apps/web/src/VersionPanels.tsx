import { useEffect, useState, type FormEvent } from "react";
import { api, type Item } from "./api";

export function DatasetVersionPanel({project, dataset}: {project:string; dataset:Item}) {
  const [versions,setVersions]=useState<Item[]>([]);
  const [active,setActive]=useState("");
  const [cases,setCases]=useState<Item[]>([]);
  const [error,setError]=useState("");
  useEffect(()=>{api<{items:Item[]}>(`/projects/${project}/datasets/${dataset.id}/versions`).then(x=>{setVersions(x.items);setActive(x.items[0]?.id||"");}).catch(e=>setError(e.message));},[project,dataset.id,dataset.current_version_id]);
  useEffect(()=>{if(active)api<{items:Item[]}>(`/projects/${project}/dataset-versions/${active}/cases?limit=25`).then(x=>setCases(x.items)).catch(e=>setError(e.message));},[project,active]);
  return <section className="version-panel"><h2>{dataset.name} · Versions</h2>{error&&<p className="error">{error}</p>}{!versions.length?<p>No imported version yet.</p>:<><div className="toolbar"><select aria-label="Dataset version" value={active} onChange={e=>setActive(e.target.value)}>{versions.map(x=><option value={x.id} key={x.id}>v{x.version_number} · {x.case_count} cases · {x.content_sha256.slice(0,8)}</option>)}</select><a className="button" href={`/api/v1/projects/${project}/dataset-versions/${active}/export?format=jsonl`} target="_blank">Export JSONL</a></div><div className="table-wrap"><table><thead><tr><th>Case ID</th><th>Input</th><th>Expected</th></tr></thead><tbody>{cases.map(x=><tr key={x.id}><td><code>{x.case_key}</code></td><td>{x.user_input}</td><td>{x.expected_output??"—"}</td></tr>)}</tbody></table></div><p className="hint">Preview shows the first 25 cases in this immutable version.</p></>}</section>;
}

export function PromptVersionPanel({project,prompt,onCreated}:{project:string;prompt:Item;onCreated:()=>void}) {
  const [versions,setVersions]=useState<Item[]>([]);
  const [before,setBefore]=useState("");
  const [after,setAfter]=useState("");
  const [error,setError]=useState("");
  async function refresh(){try{const x=await api<{items:Item[]}>(`/projects/${project}/prompts/${prompt.id}/versions`);setVersions(x.items);setBefore(x.items[1]?.id||x.items[0]?.id||"");setAfter(x.items[0]?.id||"");setError("");}catch(e){setError((e as Error).message);}}
  useEffect(()=>{refresh();},[project,prompt.id,prompt.current_version_id]);
  async function add(event:FormEvent<HTMLFormElement>){event.preventDefault();const form=new FormData(event.currentTarget);try{await api(`/projects/${project}/prompts/${prompt.id}/versions`,{method:"POST",body:JSON.stringify(Object.fromEntries(form))});event.currentTarget.reset();onCreated();refresh();}catch(e){setError((e as Error).message);}}
  const left=versions.find(x=>x.id===before);const right=versions.find(x=>x.id===after);
  return <section className="version-panel"><h2>{prompt.name} · Version history</h2>{error&&<p className="error">{error}</p>}<div className="form-row"><label>From<select value={before} onChange={e=>setBefore(e.target.value)}>{versions.map(x=><option value={x.id} key={x.id}>v{x.version_number}</option>)}</select></label><label>To<select value={after} onChange={e=>setAfter(e.target.value)}>{versions.map(x=><option value={x.id} key={x.id}>v{x.version_number}</option>)}</select></label></div><div className="diff-grid"><div><h3>System · v{left?.version_number}</h3><pre>{left?.system_template||"Empty"}</pre><h3>User · v{left?.version_number}</h3><pre>{left?.user_template||"Empty"}</pre></div><div><h3>System · v{right?.version_number}</h3><pre>{right?.system_template||"Empty"}</pre><h3>User · v{right?.version_number}</h3><pre>{right?.user_template||"Empty"}</pre></div></div><h3>New version</h3><form className="stack-form" key={versions[0]?.id} onSubmit={add}><label>System template<textarea name="system_template" rows={3} defaultValue={versions[0]?.system_template||""}/></label><label>User template<textarea name="user_template" rows={4} defaultValue={versions[0]?.user_template||"{{user_input}}"} required/></label><label>Change notes<input name="change_notes" placeholder="What changed?" /></label><button className="primary">Save new version</button></form></section>;
}
