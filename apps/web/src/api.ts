export type Item = Record<string, any>;
let csrfToken = "";

export function setCsrf(token: string) {
  csrfToken = token;
}

export async function api<T = any>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body && !(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
  if (options.method && !["GET", "HEAD"].includes(options.method)) headers.set("X-CSRF-Token", csrfToken);
  const response = await fetch((import.meta.env.VITE_API_BASE_URL || "/api/v1") + path, { ...options, headers, credentials: "include" });
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new Error(typeof detail.error?.message === "string" ? detail.error.message : typeof detail.detail === "string" ? detail.detail : `Request failed (${response.status})`);
  }
  return response.json();
}

export async function restoreSession() {
  const user = await api<Item>("/auth/me");
  const csrf = await api<{ csrf_token: string }>("/auth/csrf");
  setCsrf(csrf.csrf_token);
  return user;
}
