import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Activity, Database, FlaskConical, LayoutDashboard, LogOut, Play, Settings2, TextCursorInput, Workflow, Users } from "lucide-react";
import { api, restoreSession, setCsrf, type Item } from "./api";
import { DatasetVersionPanel, PromptVersionPanel } from "./VersionPanels";
import ReviewPanel from "./ReviewPanel";
import MembersPage from "./MembersPage";
import DashboardPanels from "./DashboardPanels";

type Section = "Overview" | "Models" | "Datasets" | "Prompts" | "Experiments" | "Results" | "Regressions" | "Settings";
const sections: { name: Section; icon: typeof Activity }[] = [
  { name: "Overview", icon: LayoutDashboard }, { name: "Models", icon: Settings2 },
  { name: "Datasets", icon: Database }, { name: "Prompts", icon: TextCursorInput },
  { name: "Experiments", icon: FlaskConical }, { name: "Results", icon: Activity }, { name: "Regressions", icon: Workflow }, { name: "Settings", icon: Users },
];

function useList(path: string, dependency: unknown) {
  const [items, setItems] = useState<Item[]>([]);
  const [error, setError] = useState("");
  const refresh = () => api<{items: Item[]}>(path).then(x => { setItems(x.items); setError(""); }).catch(e => setError(e.message));
  useEffect(() => { if (path) refresh(); }, [path, dependency]);
  return { items, error, refresh };
}

function Message({ text }: {text: string}) { return text ? <p className="error" role="alert">{text}</p> : null; }

function Auth({ onLogin }: {onLogin: (user: Item) => void}) {
  const [register, setRegister] = useState(false);
  const [error, setError] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      const data = await api<{user: Item; csrf_token: string}>(register ? "/auth/register" : "/auth/login", {
        method: "POST", body: JSON.stringify({email: form.get("email"), password: form.get("password"), display_name: form.get("name")}),
      });
      setCsrf(data.csrf_token); onLogin(data.user);
    } catch (e) { setError((e as Error).message); }
  }
  return <div className="auth-layout"><div className="auth-intro"><div className="brand">E<span>／</span> EvalLab</div><h1>Evaluate before you deploy.</h1><p>Test prompts, benchmark local models, and inspect regressions with reproducible evaluations.</p><a href="https://github.com/tushar-sharma001/EvalLab#readme">Read the documentation ↗</a></div><div className="auth-panel"><h2>{register ? "Create your account" : "Sign in"}</h2><p>Use your local EvalLab workspace.</p><form onSubmit={submit}>{register && <label>Name<input name="name" required maxLength={120} /></label>}<label>Email<input name="email" type="email" required /></label><label>Password<input name="password" type="password" required minLength={12} /></label><Message text={error}/><button className="primary" type="submit">{register ? "Create account" : "Sign in"}</button></form><button className="link-button" onClick={() => {setRegister(!register); setError("");}}>{register ? "Already have an account? Sign in" : "New to EvalLab? Create an account"}</button></div></div>;
}

function Card({ label, value }: {label: string; value: string | number}) { return <div className="stat"><span>{label}</span><strong>{value}</strong></div>; }
function Empty({ children }: {children: ReactNode}) { return <div className="empty">{children}</div>; }

function ModelPage({ project }: {project: string}) {
  const list = useList(`/projects/${project}/models`, project);
  const [error, setError] = useState("");
  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = new FormData(event.currentTarget);
    try { await api(`/projects/${project}/models`, {method:"POST", body:JSON.stringify(Object.fromEntries(form))}); event.currentTarget.reset(); list.refresh(); setError(""); }
    catch(e) {setError((e as Error).message);}
  }
  async function check(id: string) { try { const x = await api<Item>(`/projects/${project}/models/${id}/connection-test`, {method:"POST"}); alert(x.model_available ? "Provider ready" : "Ollama responded, but model is not installed"); } catch(e) {setError((e as Error).message);} }
  return <><div className="page-heading"><h1>Models</h1><p>Connect Ollama or evaluate outputs already supplied in a dataset.</p></div><form className="form-row" onSubmit={create}><label>Name<input name="name" placeholder="Local model" required /></label><label>Provider<select name="provider"><option value="ollama">Ollama</option><option value="replay">Dataset outputs</option></select></label><label>Model ID<input name="model_identifier" placeholder="llama3.2:3b" required /></label><label>Endpoint<input name="endpoint" defaultValue="http://localhost:11434" required /></label><button className="primary">Add model</button></form><Message text={error || list.error}/><div className="table-wrap"><table><thead><tr><th>Name</th><th>Model ID</th><th>Endpoint</th><th></th></tr></thead><tbody>{list.items.map(x => <tr key={x.id}><td>{x.name}</td><td><code>{x.model_identifier}</code></td><td><code>{x.endpoint}</code></td><td><button onClick={() => check(x.id)}>Test connection</button></td></tr>)}</tbody></table>{!list.items.length && <Empty>Add an Ollama model to begin evaluations.</Empty>}</div></>;
}

function DatasetPage({ project }: {project: string}) {
  const [selected,setSelected]=useState<Item|null>(null);
  const list = useList(`/projects/${project}/datasets`, project);
  const [error, setError] = useState("");
  async function create(event: FormEvent<HTMLFormElement>) { event.preventDefault(); const form = new FormData(event.currentTarget); try {await api(`/projects/${project}/datasets`,{method:"POST",body:JSON.stringify({name:form.get("name")})}); event.currentTarget.reset(); list.refresh(); setError("");} catch(e){setError((e as Error).message);} }
  async function upload(id: string, file?: File) { if(!file)return; const body = new FormData(); body.append("file",file); try {await api(`/projects/${project}/datasets/${id}/imports`,{method:"POST",body}); list.refresh(); setError("");} catch(e){setError((e as Error).message);} }
  return <><div className="page-heading"><h1>Datasets</h1><p>Import CSV, JSON or JSONL cases. Every import creates an immutable version.</p></div><form className="form-row" onSubmit={create}><label>Dataset name<input name="name" placeholder="Invoice extraction" required /></label><button className="primary">Create dataset</button></form><Message text={error || list.error}/><div className="table-wrap"><table><thead><tr><th>Name</th><th>Current version</th><th>Import cases</th></tr></thead><tbody>{list.items.map(x=><tr key={x.id}><td>{x.name}</td><td><code>{x.current_version_id || "No version"}</code></td><td><input aria-label={`Import cases into ${x.name}`} type="file" accept=".csv,.json,.jsonl" onChange={e=>upload(x.id,e.target.files?.[0])}/><button onClick={()=>setSelected(x)}>View versions</button></td></tr>)}</tbody></table>{!list.items.length && <Empty>Create a dataset, then import cases.</Empty>}</div>{selected&&<DatasetVersionPanel project={project} dataset={list.items.find(x=>x.id===selected.id)||selected}/>}<p className="hint">Required column: <code>user_input</code>. Optional: <code>case_key</code>, <code>expected_output</code>, <code>reference_answer</code>. For Dataset outputs, add <code>metadata.actual_output</code> to each JSON or JSONL case.</p></>;
}

function PromptPage({ project }: {project: string}) {
  const [selected,setSelected]=useState<Item|null>(null);
  const list = useList(`/projects/${project}/prompts`, project);
  const [error,setError]=useState("");
  async function create(event: FormEvent<HTMLFormElement>) {event.preventDefault();const form=new FormData(event.currentTarget);try{await api(`/projects/${project}/prompts`,{method:"POST",body:JSON.stringify(Object.fromEntries(form))});event.currentTarget.reset();list.refresh();setError("");}catch(e){setError((e as Error).message);}}
  return <><div className="page-heading"><h1>Prompts</h1><p>Templates use <code>{"{{user_input}}"}</code>, <code>{"{{expected_output}}"}</code> and <code>{"{{reference_answer}}"}</code> or <code>{"{{retrieved_context}}"}</code>.</p></div><form className="stack-form" onSubmit={create}><label>Name<input name="name" required placeholder="Extraction prompt" /></label><label>System template<textarea name="system_template" rows={3} /></label><label>User template<textarea name="user_template" rows={4} defaultValue={"{{user_input}}"} required /></label><button className="primary">Create prompt</button></form><Message text={error || list.error}/><div className="table-wrap"><table><thead><tr><th>Name</th><th>Current version</th><th></th></tr></thead><tbody>{list.items.map(x=><tr key={x.id}><td>{x.name}</td><td><code>{x.current_version_id}</code></td><td><button onClick={()=>setSelected(x)}>Versions</button></td></tr>)}</tbody></table>{!list.items.length && <Empty>Create a prompt to configure an experiment.</Empty>}</div>{selected&&<PromptVersionPanel project={project} prompt={list.items.find(x=>x.id===selected.id)||selected} onCreated={list.refresh}/>}</>;
}

function ExperimentPage({project,onRun}:{project:string;onRun:(id:string)=>void}) {
  const datasets=useList(`/projects/${project}/datasets`,project);
  const prompts=useList(`/projects/${project}/prompts`,project);
  const models=useList(`/projects/${project}/models`,project);
  const experiments=useList(`/projects/${project}/experiments`,project);
  const definitions=useList("/metrics",project);
  const [error,setError]=useState("");
  async function create(event:FormEvent<HTMLFormElement>){event.preventDefault();const form=new FormData(event.currentTarget);try{const metrics=form.getAll("metrics");const metric_configs=JSON.parse(String(form.get("metric_configs")||"{}"));if(!metric_configs||Array.isArray(metric_configs)||typeof metric_configs!=="object")throw new Error("Metric configuration must be a JSON object.");await api(`/projects/${project}/experiments`,{method:"POST",body:JSON.stringify({name:form.get("name"),dataset_version_id:form.get("dataset_version_id"),prompt_version_id:form.get("prompt_version_id"),model_id:form.get("model_id"),metrics,metric_configs})});event.currentTarget.reset();experiments.refresh();setError("");}catch(e){setError((e as Error).message);}}
  async function run(id:string){try{const x=await api<Item>(`/projects/${project}/experiments/${id}/runs`,{method:"POST",headers:{"Idempotency-Key":crypto.randomUUID()}});onRun(x.id);setError("");}catch(e){setError((e as Error).message);}}
  return <><div className="page-heading"><h1>Experiments</h1><p>Each run freezes its dataset, prompt, model settings and metrics.</p></div><form className="stack-form" onSubmit={create}><label>Name<input name="name" required placeholder="Baseline evaluation" /></label><div className="form-row"><label>Dataset version<select name="dataset_version_id" required><option value="">Select dataset</option>{datasets.items.filter(x=>x.current_version_id).map(x=><option key={x.id} value={x.current_version_id}>{x.name}</option>)}</select></label><label>Prompt version<select name="prompt_version_id" required><option value="">Select prompt</option>{prompts.items.map(x=><option key={x.id} value={x.current_version_id}>{x.name}</option>)}</select></label><label>Model<select name="model_id" required><option value="">Select model</option>{models.items.map(x=><option key={x.id} value={x.id}>{x.name}</option>)}</select></label></div><fieldset><legend>Metrics</legend>{definitions.items.map(x=><label className="check" key={x.id} title={x.description}><input type="checkbox" name="metrics" value={x.id} defaultChecked={x.id==="exact_match"}/>{x.id}</label>)}</fieldset><label>Metric configuration (JSON)<textarea className="mono" name="metric_configs" rows={4} defaultValue="{}" /></label><p className="hint">For metrics that require settings, use the metric ID as a key. Example: {"{\"length_constraint\":{\"min_chars\":1}}"}.</p><button className="primary">Create experiment</button></form><Message text={error || experiments.error}/><div className="table-wrap"><table><thead><tr><th>Name</th><th>Metrics</th><th></th></tr></thead><tbody>{experiments.items.map(x=><tr key={x.id}><td>{x.name}</td><td>{x.metrics.join(", ")}</td><td><button onClick={()=>run(x.id)}><Play size={14}/> Run</button></td></tr>)}</tbody></table>{!experiments.items.length && <Empty>Configure an experiment after adding a model, dataset and prompt.</Empty>}</div></>;
}

function ResultsPage({project,selectedRun}:{project:string;selectedRun:string|null}) {
  const runs=useList(`/projects/${project}/runs`,project);
  const [runId,setRunId]=useState(selectedRun || "");
  const [results,setResults]=useState<Item[]>([]);
  const [detail,setDetail]=useState<Item|null>(null);
  const [error,setError]=useState("");
  const [processing,setProcessing]=useState(false);
  useEffect(()=>{if(selectedRun)setRunId(selectedRun);},[selectedRun]);
  useEffect(()=>{if(!runId)return;let active=true;const poll=()=>{api<{items:Item[]}>(`/projects/${project}/runs/${runId}/results`).then(x=>{if(active)setResults(x.items);}).catch(e=>{if(active)setError(e.message);});runs.refresh();};poll();const timer=setInterval(poll,3000);return()=>{active=false;clearInterval(timer);};},[project,runId]);
  async function retry(id:string){try{const run=await api<Item>(`/projects/${project}/results/${id}/retry`,{method:"POST",headers:{"Idempotency-Key":crypto.randomUUID()}});setRunId(run.id);setDetail(null);runs.refresh();}catch(e){setError((e as Error).message);}}
  async function cancel(){try{await api(`/projects/${project}/runs/${runId}/cancel`,{method:"POST"});runs.refresh();}catch(e){setError((e as Error).message);}}
  async function processRemaining(){
    setProcessing(true);setError("");
    try{
      let state=await api<Item>(`/projects/${project}/runs/${runId}`);
      while(["queued","running"].includes(state.status)){
        const next=await api<Item>(`/projects/${project}/runs/${runId}/advance`,{method:"POST"});
        runs.refresh();
        if(["queued","running"].includes(next.status)&&next.completed_units+next.failed_units===state.completed_units+state.failed_units)break;
        state=next;
      }
    }catch(e){setError((e as Error).message);}finally{setProcessing(false);}
  }
  const current=runs.items.find(x=>x.id===runId);
  return <><div className="page-heading"><h1>Results</h1><p>Stored model responses and metric scores. Runs refresh while the worker is active.</p></div><div className="toolbar"><select aria-label="Select run" value={runId} onChange={e=>{setRunId(e.target.value);setDetail(null);}}><option value="">Select run</option>{runs.items.map(x=><option value={x.id} key={x.id}>{x.id.slice(0,8)} · {x.status}</option>)}</select>{current && <span className="status">{current.status} · {current.completed_units + current.failed_units}/{current.total_units}</span>}{current && ["queued","running"].includes(current.status) && <button onClick={processRemaining} disabled={processing}>{processing?"Processing…":"Process remaining cases"}</button>}{current && ["queued","running"].includes(current.status) && <button onClick={cancel}>Cancel run</button>}{current && <><a className="button" href={`/api/v1/projects/${project}/runs/${runId}/export?format=json`} target="_blank">JSON</a><a className="button" href={`/api/v1/projects/${project}/runs/${runId}/export?format=csv`} target="_blank">CSV</a><a className="button" href={`/api/v1/projects/${project}/runs/${runId}/export?format=html`} target="_blank">Print report</a></>}</div><Message text={error || runs.error}/><div className="table-wrap"><table><thead><tr><th>Case</th><th>Status</th><th>Scores</th><th>Latency</th></tr></thead><tbody>{results.map(x=><tr key={x.id} onClick={()=>setDetail(x)} className="clickable"><td>{x.case_key}</td><td>{x.status}</td><td>{x.metrics.map((m:Item)=>`${m.id}: ${m.score ?? m.status}`).join(" · ")}</td><td>{x.latency_ms == null ? "—" : Math.round(x.latency_ms)+" ms"}</td></tr>)}</tbody></table>{!results.length && <Empty>{runId ? "No results recorded yet." : "Select a run to inspect results."}</Empty>}</div>{detail && <div className="inspector"><div className="inspector-head"><h2>Case {detail.case_key}</h2><button onClick={()=>setDetail(null)}>Close</button></div><h3>Input</h3><pre>{detail.user_input}</pre><h3>System prompt</h3><pre>{detail.system_prompt||"Empty"}</pre><h3>Rendered prompt</h3><pre>{detail.rendered_prompt}</pre><h3>Expected</h3><pre>{detail.expected_output ?? "Not supplied"}</pre><h3>Model configuration</h3><pre>{JSON.stringify(detail.model_config,null,2)}</pre>{detail.retrieved_context&&<><h3>Retrieved context</h3><pre>{JSON.stringify(detail.retrieved_context,null,2)}</pre></>}<h3>Actual</h3><pre>{detail.actual_output ?? detail.error_message ?? "No output"}</pre>{detail.status==="failed" && <button onClick={()=>retry(detail.id)}>Retry failed case</button>}<h3>Metrics</h3>{detail.metrics.map((m:Item)=><p key={m.id}>{m.id}: {m.score ?? m.status} {m.explanation && "· "+m.explanation}</p>)}<ReviewPanel project={project} resultId={detail.id}/></div>}</>;
}

function ComparisonPage({project}:{project:string}){
  const runs=useList(`/projects/${project}/runs`,project);
  const [report,setReport]=useState<Item|null>(null);
  const [error,setError]=useState("");
  async function compareRuns(event:FormEvent<HTMLFormElement>){
    event.preventDefault();const form=new FormData(event.currentTarget);
    const baseline_run_id=String(form.get("baseline"));const candidate_run_id=String(form.get("candidate"));
    if(baseline_run_id===candidate_run_id){setError("Select two different runs.");return;}
    try{const x=await api<Item>(`/projects/${project}/regressions`,{method:"POST",body:JSON.stringify({baseline_run_id,candidate_run_id,rules:[{kind:"no_new_failures"}]})});setReport(x);setError("");}
    catch(e){setError((e as Error).message);}
  }
  const finished=runs.items.filter(x=>["completed","completed_with_errors"].includes(x.status));
  return <><div className="page-heading"><h1>Regressions</h1><p>Compare completed runs by matched cases and recorded metric versions.</p></div><form className="form-row" onSubmit={compareRuns}><label>Baseline<select name="baseline" required><option value="">Select run</option>{finished.map(x=><option value={x.id} key={x.id}>{x.id.slice(0,8)} · {x.status}</option>)}</select></label><label>Candidate<select name="candidate" required><option value="">Select run</option>{finished.map(x=><option value={x.id} key={x.id}>{x.id.slice(0,8)} · {x.status}</option>)}</select></label><button className="primary">Compare runs</button></form><Message text={error||runs.error}/>{report?<><div className="stats"><Card label="Outcome" value={report.outcome}/><Card label="Paired cases" value={report.paired_count}/><Card label="New failures" value={report.newly_failing.length}/><Card label="Recovered" value={report.recovered.length}/></div>{report.warnings.map((warning:string)=><p className="error" key={warning}>{warning}</p>)}<h2>Metric changes</h2><div className="table-wrap"><table><thead><tr><th>Metric</th><th>Baseline mean</th><th>Candidate mean</th><th>Change</th><th>Sample size</th></tr></thead><tbody>{Object.entries(report.metric_changes).map(([id,raw])=>{const x=raw as Item;return <tr key={id}><td>{id}</td><td>{x.baseline.mean?.toFixed(3)??"Unavailable"}</td><td>{x.candidate.mean?.toFixed(3)??"Unavailable"}</td><td>{x.delta?.toFixed(3)??"Unavailable"}</td><td>{x.candidate.count}</td></tr>;})}</tbody></table></div><p className="hint">P95 latency: {report.latency_p95_ms.baseline?.toFixed(0)??"—"} ms (n={report.latency_sample_count.baseline}) → {report.latency_p95_ms.candidate?.toFixed(0)??"—"} ms (n={report.latency_sample_count.candidate})</p></>:<Empty>Select two completed runs to calculate a regression report.</Empty>}</>;
}

export default function App(){
  const [user,setUser]=useState<Item|null>(null);const [loading,setLoading]=useState(true);const [projects,setProjects]=useState<Item[]>([]);const [project,setProject]=useState("");const [section,setSection]=useState<Section>("Overview");const [error,setError]=useState("");const [selectedRun,setSelectedRun]=useState<string|null>(null);const [apiReady,setApiReady]=useState<boolean|null>(null);
  useEffect(()=>{api("/health/ready").then(()=>{setApiReady(true);return restoreSession().then(setUser).catch(()=>{});}).catch(()=>setApiReady(false)).finally(()=>setLoading(false));},[]);
  useEffect(()=>{if(user)api<{items:Item[]}>("/projects").then(x=>{setProjects(x.items);if(!project && x.items.length)setProject(x.items[0].id);}).catch(e=>setError(e.message));},[user]);
  async function addProject(event:FormEvent<HTMLFormElement>){event.preventDefault();const form=new FormData(event.currentTarget);try{const created=await api<Item>("/projects",{method:"POST",body:JSON.stringify({name:form.get("name")})});setProjects([...projects,created]);setProject(created.id);setError("");}catch(e){setError((e as Error).message);}}
  async function logout(){await api("/auth/logout",{method:"POST"});setUser(null);setCsrf("");}
  if(loading)return <div className="loading">Loading EvalLab…</div>;
  if(apiReady===false)return <div className="auth-layout"><div className="auth-intro"><div className="brand">E<span>／</span> EvalLab</div><h1>Evaluation workspace</h1><p>The frontend is deployed. The hosted API and database are being connected, so sign-in and evaluations are not available yet.</p><a href="https://github.com/tushar-sharma001/EvalLab/pull/1">Follow the build ↗</a></div></div>;
  if(!user)return <Auth onLogin={setUser}/>;
  const current=projects.find(x=>x.id===project);
  return <div className="app"><aside><div className="brand">E<span>／</span> EvalLab</div><div className="side-label">WORKSPACE</div><select className="project-select" value={project} onChange={e=>{setProject(e.target.value);setSection("Overview");}}><option value="">Select project</option>{projects.map(x=><option key={x.id} value={x.id}>{x.name}</option>)}</select><nav>{sections.map(({name,icon:Icon})=><button key={name} className={section===name?"active":""} onClick={()=>setSection(name)}><Icon size={16}/>{name}</button>)}</nav><div className="side-bottom"><span>{user.display_name}</span><button title="Sign out" onClick={logout}><LogOut size={16}/></button></div></aside><main><header><div><span>Workspace</span><span className="crumb">/</span><strong>{current?.name || "Projects"}</strong><span className="crumb">/</span>{section}</div><span className="header-note"><Workflow size={15}/> Reproducible evaluations</span></header><div className="content">{!project?<><div className="page-heading"><h1>Create a project</h1><p>Projects keep datasets, prompts, models and results together.</p></div><form className="form-row" onSubmit={addProject}><label>Project name<input name="name" required placeholder="Document extraction"/></label><button className="primary">Create project</button></form><Message text={error}/></>:section==="Overview"?<Overview project={project} onSelectRun={id=>{setSelectedRun(id);setSection("Results");}}/>:section==="Models"?<ModelPage project={project}/>:section==="Datasets"?<DatasetPage project={project}/>:section==="Prompts"?<PromptPage project={project}/>:section==="Experiments"?<ExperimentPage project={project} onRun={id=>{setSelectedRun(id);setSection("Results");}}/>:section==="Results"?<ResultsPage project={project} selectedRun={selectedRun}/>:section==="Regressions"?<ComparisonPage project={project}/>:<MembersPage project={project} userId={user.id}/> }</div></main></div>;
}

function Overview({project,onSelectRun}:{project:string;onSelectRun:(id:string)=>void}){
  const [data,setData]=useState<Item|null>(null);const [error,setError]=useState("");
  useEffect(()=>{api<Item>(`/projects/${project}/dashboard`).then(setData).catch(e=>setError(e.message));},[project]);
  return <><div className="page-heading"><h1>Overview</h1><p>Evaluation activity for this project, calculated from stored runs.</p></div><Message text={error}/>{data && <><div className="stats"><Card label="Runs" value={data.total_runs}/><Card label="Evaluated cases" value={data.evaluated_cases}/><Card label="Failed cases" value={data.failed_cases}/></div><DashboardPanels data={data}/><h2>Recent runs</h2><div className="table-wrap"><table><thead><tr><th>Run</th><th>Status</th><th>Cases</th><th>Created</th></tr></thead><tbody>{data.recent_runs.map((x:Item)=><tr key={x.id} className="clickable" onClick={()=>onSelectRun(x.id)}><td><code>{x.id.slice(0,8)}</code></td><td>{x.status}</td><td>{x.completed_units}/{x.total_units}</td><td>{new Date(x.created_at).toLocaleString()}</td></tr>)}</tbody></table>{!data.recent_runs.length && <Empty>No evaluations yet. Add a model, dataset and prompt, then create an experiment.</Empty>}</div></>}</>;
}
