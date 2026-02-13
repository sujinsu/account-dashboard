import { useState } from "react";

import LoginForm from "./components/LoginForm";
import { fetchMe, login } from "./lib/api";

export default function App() {
  const [token, setToken] = useState<string>("");
  const [email, setEmail] = useState<string>("");
  const [name, setName] = useState<string>("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string>("");

  const handleLogin = async (userEmail: string, password: string) => {
    setLoading(true);
    setError("");
    try {
      const accessToken = await login({ username: userEmail, password });
      const me = await fetchMe(accessToken);
      setToken(accessToken);
      setEmail(me.email);
      setName(me.full_name);
    } catch {
      setError("Login failed. Register a user first with /api/v1/auth/register.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="mx-auto grid min-h-screen max-w-4xl gap-8 p-6 md:grid-cols-2">
      <section className="flex flex-col justify-center">
        <h1 className="text-4xl font-bold tracking-tight text-slate-900">Account Dashboard</h1>
        <p className="mt-3 text-slate-600">
          FastAPI + PostgreSQL + JWT + React + Tailwind scaffold with Docker support.
        </p>
        {token ? (
          <div className="mt-6 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-emerald-900">
            <p className="font-semibold">Authenticated</p>
            <p className="text-sm">Email: {email}</p>
            <p className="text-sm">Name: {name}</p>
          </div>
        ) : null}
      </section>

      <section className="flex items-center">
        <div className="w-full">
          <LoginForm onSubmit={handleLogin} loading={loading} />
          {error ? <p className="mt-3 text-sm text-red-600">{error}</p> : null}
        </div>
      </section>
    </main>
  );
}
