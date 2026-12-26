import { useEffect, useState, type FormEvent } from "react";
import { api, type Item } from "./api";

export default function ApiKeysPanel() {
  const [keys, setKeys] = useState<Item[]>([]);
  const [created, setCreated] = useState("");
  const [error, setError] = useState("");
  async function refresh() {
    try { const result = await api<{items: Item[]}>("/auth/api-keys"); setKeys(result.items); setError(""); }
    catch (e) { setError((e as Error).message); }
  }
  useEffect(() => { refresh(); }, []);
  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      const result = await api<Item>("/auth/api-keys", {method: "POST", body: JSON.stringify({
        name: form.get("name"), scopes: form.getAll("scopes"), expires_days: Number(form.get("expires_days"))
      })});
      setCreated(result.api_key); event.currentTarget.reset(); refresh();
    } catch (e) { setError((e as Error).message); }
  }
  async function revoke(id: string) {
    if (!window.confirm("Revoke this API key?")) return;
    try { await api("/auth/api-keys/" + id, {method: "DELETE"}); refresh(); }
    catch (e) { setError((e as Error).message); }
  }
  return <section><h2>API keys</h2><p className="hint">Keys use your project memberships. Read and write scopes restrict API requests. Keep keys outside source control.</p>
    <form className="form-row" onSubmit={create}><label>Name<input name="name" required placeholder="CI evaluator"/></label>
      <label>Expires in days<input name="expires_days" type="number" min="1" max="365" defaultValue="90" required/></label>
      <label><input type="checkbox" name="scopes" value="read" defaultChecked/> Read</label>
      <label><input type="checkbox" name="scopes" value="write"/> Write</label>
      <button className="primary">Create key</button></form>
    {created && <div role="status" className="empty"><strong>Copy this key now. It appears only once.</strong><p><code>{created}</code></p><button onClick={() => {navigator.clipboard.writeText(created);}}>Copy</button><button onClick={() => setCreated("")}>Dismiss</button></div>}
    {error && <p className="error" role="alert">{error}</p>}
    <div className="table-wrap"><table><thead><tr><th>Name</th><th>Prefix</th><th>Scopes</th><th>Expires</th><th></th></tr></thead>
      <tbody>{keys.filter(x => !x.revoked_at).map(x => <tr key={x.id}><td>{x.name}</td><td><code>{x.prefix}</code></td><td>{x.scopes.join(", ")}</td><td>{x.expires_at ? new Date(x.expires_at).toLocaleDateString() : "Never"}</td><td><button onClick={() => revoke(x.id)}>Revoke</button></td></tr>)}</tbody></table></div>
  </section>;
}
