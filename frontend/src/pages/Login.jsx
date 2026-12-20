import { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { ErrorBox } from "../components/ui";

export default function Login() {
  const { user, signIn } = useAuth();
  const nav = useNavigate();
  const [form, setForm] = useState({ username: "", password: "" });
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  if (user) return <Navigate to="/" replace />;

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      signIn(await api.post("/auth/login", form));
      nav("/");
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="auth">
      <div className="auth-hero">
        <h1 className="logo big">Cine<span>Match</span></h1>
        <p>A hybrid movie recommender. It uses demographic, knowledge-based, content-based, collaborative
          filtering and matrix factorization models, trained on 1 million MovieLens ratings.</p>
      </div>
      <form className="panel auth-form" onSubmit={submit}>
        <h2>Sign in</h2>
        <label>Username<input value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} required autoFocus /></label>
        <label>Password<input type="password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} required /></label>
        <ErrorBox error={error} />
        <button className="btn" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
        <p className="muted small">New here? <Link to="/register">Create an account</Link></p>
      </form>
    </div>
  );
}
