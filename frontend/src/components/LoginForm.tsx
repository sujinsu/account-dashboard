import { FormEvent, useState } from "react";

type Props = {
  onSubmit: (email: string, password: string) => Promise<void>;
  loading: boolean;
};

export default function LoginForm({ onSubmit, loading }: Props) {
  const [email, setEmail] = useState("demo@example.com");
  const [password, setPassword] = useState("password");

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    await onSubmit(email, password);
  };

  return (
    <form className="space-y-4 rounded-xl bg-white p-6 shadow" onSubmit={handleSubmit}>
      <h2 className="text-xl font-semibold text-slate-900">Sign in</h2>
      <div>
        <label className="mb-1 block text-sm font-medium text-slate-700">Email</label>
        <input
          type="email"
          className="w-full rounded-lg border border-slate-300 px-3 py-2 outline-none focus:border-brand-600"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
        />
      </div>
      <div>
        <label className="mb-1 block text-sm font-medium text-slate-700">Password</label>
        <input
          type="password"
          className="w-full rounded-lg border border-slate-300 px-3 py-2 outline-none focus:border-brand-600"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
        />
      </div>
      <button
        type="submit"
        className="w-full rounded-lg bg-brand-600 px-3 py-2 font-medium text-white hover:bg-brand-700 disabled:opacity-60"
        disabled={loading}
      >
        {loading ? "Signing in..." : "Sign in"}
      </button>
    </form>
  );
}
