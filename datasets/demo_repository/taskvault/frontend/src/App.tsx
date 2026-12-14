import { useAuth } from "./hooks/useAuth";
import { FilesPage } from "./pages/FilesPage";
import { LoginPage } from "./pages/LoginPage";

export default function App() {
  const { loggedIn, error, login, logout } = useAuth();
  return loggedIn ? <FilesPage onLogout={logout} /> : <LoginPage onLogin={login} error={error} />;
}
