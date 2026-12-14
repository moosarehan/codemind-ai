import { useState } from "react";
import { login as apiLogin, logout as apiLogout } from "../api/client";

export function useAuth() {
  const [loggedIn, setLoggedIn] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function login(email: string, password: string) {
    try {
      await apiLogin(email, password);
      setLoggedIn(true);
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function logout() {
    await apiLogout();
    setLoggedIn(false);
  }

  return { loggedIn, error, login, logout };
}
