import { useEffect, useState } from "react";
import { clearToken, getMe, getToken, type User } from "./api/client";
import { AuthPage } from "./components/AuthPage";
import { Dashboard } from "./components/Dashboard";

export function App() {
  const [user, setUser] = useState<User | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);

  async function loadUser() {
    if (!getToken()) {
      setUser(null);
      setCheckingAuth(false);
      return;
    }

    try {
      const me = await getMe();
      setUser(me);
    } catch {
      clearToken();
      setUser(null);
    } finally {
      setCheckingAuth(false);
    }
  }

  useEffect(() => {
    loadUser();
  }, []);

  function handleLogout() {
    clearToken();
    setUser(null);
  }

  if (checkingAuth) {
    return (
      <div className="min-h-screen bg-zinc-950 text-zinc-400 flex items-center justify-center text-sm">
        Loading...
      </div>
    );
  }

  if (!user) {
    return <AuthPage onAuthSuccess={loadUser} />;
  }

  return (
    <div className="min-h-screen bg-zinc-950 text-zinc-100">
      <header className="h-[53px] border-b border-zinc-800 pl-4 pr-6 flex items-center justify-between">
        <span className="text-[28px] leading-none font-medium tracking-[-0.04em]">Conduit</span>
        <div className="flex items-center gap-4 text-sm">
          <span className="text-zinc-400">{user.email}</span>
          <button
            onClick={handleLogout}
            className="text-xs px-3 py-1.5 rounded-md border border-zinc-700 hover:bg-zinc-800 cursor-pointer"
          >
            Sign Out
          </button>
        </div>
      </header>

      <div className="flex h-0.5">
        {["bg-zinc-500", "bg-red-500", "bg-orange-500", "bg-blue-500", "bg-yellow-400", "bg-emerald-500"].map(
          (color) => (
            <span key={color} className={`flex-1 ${color}`} />
          )
        )}
      </div>

      <Dashboard />
    </div>
  );
}

export default App;