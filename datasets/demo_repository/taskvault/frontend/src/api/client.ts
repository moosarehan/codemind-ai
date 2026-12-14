// Thin fetch wrapper for the TaskVault API.
const API_BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export interface FileItem {
  id: number;
  filename: string;
  size_bytes: number;
  content_type: string;
}

let accessToken: string | null = null;

export function setToken(token: string | null) {
  accessToken = token;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (res.status === 401) {
    setToken(null);
    throw new Error("Session expired, please log in again");
  }
  if (!res.ok) throw new Error((await res.json()).detail ?? res.statusText);
  return res.status === 204 ? (undefined as T) : res.json();
}

export async function login(email: string, password: string) {
  const data = await request<{ access_token: string; expires_in: number }>("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  setToken(data.access_token);
  return data;
}

export const logout = () => request<void>("/api/auth/logout", { method: "POST" });

export const listFiles = () => request<FileItem[]>("/api/files");

export function uploadFile(file: File) {
  const form = new FormData();
  form.append("file", file);
  return request<FileItem>("/api/files", { method: "POST", body: form });
}

export const deleteFile = (id: number) => request<void>(`/api/files/${id}`, { method: "DELETE" });
