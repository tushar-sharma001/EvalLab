import ApiKeysPanel from "./ApiKeysPanel";
import { useEffect, useState, type FormEvent } from "react";
import { api, type Item } from "./api";

export default function MembersPage({project, userId}: {project: string; userId: string}) {
  const [members,setMembers]=useState<Item[]>([]);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  const path=`/projects/${project}/members`;
  async function refresh(){try{const response=await api<{items:Item[]}>(path);setMembers(response.items);setError("");}catch(e){setError((e as Error).message);}}
  useEffect(()=>{refresh();},[project]);
  const owner=members.some(x=>x.user_id===userId&&x.role==="owner");
  async function add(event:FormEvent<HTMLFormElement>){event.preventDefault();const form=new FormData(event.currentTarget);try{await api(path,{method:"POST",body:JSON.stringify(Object.fromEntries(form))});event.currentTarget.reset();setNotice("Member added.");refresh();}catch(e){setError((e as Error).message);}}
  async function change(id:string,role:string){try{await api(path+"/"+id,{method:"PATCH",body:JSON.stringify({role})});setNotice("Role updated.");refresh();}catch(e){setError((e as Error).message);}}
  async function remove(id:string){if(!window.confirm("Remove this member from the project?"))return;try{await api(path+"/"+id,{method:"DELETE"});setNotice("Member removed.");refresh();}catch(e){setError((e as Error).message);}}
  return <><div className="page-heading"><h1>Settings</h1><p>Project access is enforced by the API for every project resource.</p></div><h2>Members</h2>{owner&&<form className="form-row" onSubmit={add}><label>Registered user email<input name="email" type="email" required placeholder="teammate@example.com"/></label><label>Role<select name="role"><option value="viewer">Viewer</option><option value="editor">Editor</option></select></label><button className="primary">Add member</button></form>}{notice&&<p role="status">{notice}</p>}{error&&<p className="error" role="alert">{error}</p>}<div className="table-wrap"><table><thead><tr><th>Name</th><th>Email</th><th>Role</th><th></th></tr></thead><tbody>{members.map(x=><tr key={x.user_id}><td>{x.display_name}</td><td>{x.email}</td><td>{owner&&x.role!=="owner"?<select aria-label={`Role for ${x.email}`} value={x.role} onChange={e=>change(x.user_id,e.target.value)}><option value="viewer">Viewer</option><option value="editor">Editor</option></select>:x.role}</td><td>{owner&&x.role!=="owner"&&<button onClick={()=>remove(x.user_id)}>Remove</button>}</td></tr>)}</tbody></table></div><p className="hint">Viewers can inspect runs and datasets. Editors can create and run evaluations. Only the owner can manage membership.</p><ApiKeysPanel/></>;
}
