import { useEffect, useState, type FormEvent } from "react";
import { api, type Item } from "./api";

export default function ReviewPanel({project, resultId}: {project: string; resultId: string}) {
  const [reviews,setReviews]=useState<Item[]>([]);
  const [error,setError]=useState("");
  const [saved,setSaved]=useState(false);
  const path=`/projects/${project}/results/${resultId}`;
  async function refresh(){try{const data=await api<{items:Item[]}>(path+"/reviews");setReviews(data.items);setError("");}catch(e){setError((e as Error).message);}}
  useEffect(()=>{refresh();setSaved(false);},[project,resultId]);
  async function submit(event:FormEvent<HTMLFormElement>){
    event.preventDefault();
    const form=new FormData(event.currentTarget);
    try{await api(path+"/review",{method:"PUT",body:JSON.stringify({verdict:form.get("verdict"),notes:form.get("notes")})});await refresh();setSaved(true);}
    catch(e){setError((e as Error).message);}
  }
  return <section className="review-panel"><h3>Human review</h3><p className="hint">Manual annotations stay separate from automatic scores.</p><form onSubmit={submit}><label>Verdict<select name="verdict" defaultValue="uncertain"><option value="correct">Correct</option><option value="incorrect">Incorrect</option><option value="uncertain">Uncertain</option><option value="requires_review">Requires review</option></select></label><label>Notes<textarea name="notes" rows={3} maxLength={2000}/></label><button className="primary">Save review</button></form>{saved&&<p role="status">Review saved.</p>}{error&&<p className="error" role="alert">{error}</p>}{reviews.length>0&&<div><h3>Review history</h3>{reviews.map(x=><p key={x.id}><strong>{x.verdict}</strong> · {x.notes||"No notes"} <span className="hint">({new Date(x.updated_at).toLocaleString()})</span></p>)}</div>}</section>;
}
