"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useCallback } from "react";
import { api, setLoggingOut } from "@/lib/api/client";
import { endpoints, qk } from "@/lib/api/endpoints";
import { useUiStore } from "@/stores/ui-store";
import type { User } from "@/types/api";

export interface AuthResult {
  user: User;
  default_workspace_id?: string;
}

export function useMe(enabled = true) {
  return useQuery({ queryKey: qk.me, queryFn: endpoints.me, enabled, staleTime: 60_000 });
}

export async function login(email: string, password: string) {
  return api<AuthResult>("/api/auth/login", { method: "POST", json: { email, password } });
}

export async function register(display_name: string, email: string, password: string, invite_code?: string) {
  const json = invite_code ? { display_name, email, password, invite_code } : { display_name, email, password };
  return api<AuthResult>("/api/auth/register", { method: "POST", json });
}

/** Logout: revoke the backend session, clear the HttpOnly cookie (server), then drop all private client state. */
export function useLogout() {
  const qc = useQueryClient();
  const router = useRouter();
  const set = useUiStore((s) => s.set);
  return useCallback(async () => {
    setLoggingOut(true);
    await qc.cancelQueries();
    try {
      await api("/api/auth/logout", { method: "POST" });
    } finally {
      qc.clear();
      set({ workspaceId: null, repositoryId: null });
      router.replace("/login");
      router.refresh();
      // Re-arm expiry handling once the login page has taken over.
      setTimeout(() => setLoggingOut(false), 1500);
    }
  }, [qc, router, set]);
}
