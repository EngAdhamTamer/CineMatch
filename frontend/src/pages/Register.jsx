import { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth, useMeta } from "../auth";
import { ErrorBox, Spinner } from "../components/ui";

export function GenrePicker({ genres, value, onChange, max }) {
  const toggle = (g) => {
    if (value.includes(g)) onChange(value.filter((x) => x !== g));
    else if (!max || value.length < max) onChange([...value, g]);
  };
  return (
    <div className="chips">
      {genres.map((g) => (
        <button type="button" key={g} className={`chip ${value.includes(g) ? "on" : ""}`} onClick={() => toggle(g)}>
          {g}
        </button>
      ))}
    </div>
  );
}

export default function Register() {
  const { user, signIn } = useAuth();
  const meta = useMeta();
  const nav = useNavigate();
  const [form, setForm] = useState({ username: "", password: "", gender: "", age: "", occupation: "", favorite_genres: [] });
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  if (user) return <Navigate to="/" replace />;
  if (!meta) return <Spinner />;
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const body = { ...form, age: Number(form.age), occupation: Number(form.occupation) };
      signIn(await api.post("/auth/register", body));
      nav("/onboarding");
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
        <p>Your age group, gender and occupation feed the <b>demographic</b> recommender. Your favourite genres feed
          the <b>knowledge-based</b> one. With these two you get useful picks before you rate a single movie
          (cold start).</p>
      </div>
      <form className="panel auth-form wide" onSubmit={submit}>
        <h2>Create your account</h2>
        <div className="two">
          <label>Username<input value={form.username} onChange={set("username")} required minLength={3} /></label>
          <label>Password<input type="password" value={form.password} onChange={set("password")} required minLength={6} /></label>
        </div>
        <div className="three">
          <label>Gender
            <select value={form.gender} onChange={set("gender")} required>
              <option value="" disabled>Select…</option>
              <option value="F">Female</option>
              <option value="M">Male</option>
            </select>
          </label>
          <label>Age group
            <select value={form.age} onChange={set("age")} required>
              <option value="" disabled>Select…</option>
              {meta.age_groups.map((a) => <option key={a.value} value={a.value}>{a.label}</option>)}
            </select>
          </label>
          <label>Occupation
            <select value={form.occupation} onChange={set("occupation")} required>
              <option value="" disabled>Select…</option>
              {meta.occupations.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
          </label>
        </div>
        <label>Favourite genres <span className="muted small">(pick up to 5)</span></label>
        <GenrePicker genres={meta.genres} value={form.favorite_genres} max={5}
          onChange={(v) => setForm({ ...form, favorite_genres: v })} />
        <ErrorBox error={error} />
        <button className="btn" disabled={busy}>{busy ? "Creating…" : "Create account"}</button>
        <p className="muted small">Already have an account? <Link to="/login">Sign in</Link></p>
      </form>
    </div>
  );
}
