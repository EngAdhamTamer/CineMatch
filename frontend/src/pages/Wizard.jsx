import { useState } from "react";
import { api } from "../api";
import { useMeta } from "../auth";
import { Badge, ErrorBox, Grid, Spinner } from "../components/ui";
import { GenrePicker } from "./Register";

const THIS_YEAR = new Date().getFullYear();
const EMPTY = { genres: [], mood: "", exclude_genres: [], year_from: "", year_to: "", min_rating: "", max_runtime: "", popularity: "any" };

export default function Wizard() {
  const meta = useMeta();
  const [c, setC] = useState(EMPTY);
  const [res, setRes] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  if (!meta) return <Spinner />;
  const set = (k) => (e) => setC({ ...c, [k]: e.target.value });
  const num = (v) => (v === "" ? null : Number(v));

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setRes(await api.post("/recommendations/wizard", {
        ...c, mood: c.mood || null, year_from: num(c.year_from), year_to: num(c.year_to),
        min_rating: num(c.min_rating), max_runtime: num(c.max_runtime),
      }));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Movie Night Wizard <Badge approach="knowledge" /></h1>
          <p className="muted">Tell us what you want tonight. Hard constraints filter the catalogue and a utility function
            ranks what is left. If too few movies match, the least important constraints are relaxed and we tell you which.
            No rating history is needed.</p>
        </div>
      </div>
      <form className="panel wizard" onSubmit={submit}>
        <label>Mood</label>
        <div className="chips">
          {meta.moods.map((m) => (
            <button type="button" key={m.value} className={`chip ${c.mood === m.value ? "on" : ""}`}
              title={m.genres.join(", ")} onClick={() => setC({ ...c, mood: c.mood === m.value ? "" : m.value })}>
              {m.value}
            </button>
          ))}
        </div>
        <label>Must include one of these genres</label>
        <GenrePicker genres={meta.genres} value={c.genres} onChange={(v) => setC({ ...c, genres: v })} />
        <label>Exclude genres</label>
        <GenrePicker genres={meta.genres} value={c.exclude_genres} onChange={(v) => setC({ ...c, exclude_genres: v })} />
        <div className="four">
          <label>Released from<input type="number" min="1919" max={THIS_YEAR} placeholder="e.g. 1980" value={c.year_from} onChange={set("year_from")} /></label>
          <label>Released until<input type="number" min="1919" max={THIS_YEAR} placeholder="e.g. 2015" value={c.year_to} onChange={set("year_to")} /></label>
          <label>Minimum rating
            <select value={c.min_rating} onChange={set("min_rating")}>
              <option value="">Any</option>
              <option value="3.5">3.5+ ★</option>
              <option value="3.8">3.8+ ★</option>
              <option value="4">4.0+ ★</option>
              <option value="4.2">4.2+ ★</option>
            </select>
          </label>
          <label>Popularity
            <select value={c.popularity} onChange={set("popularity")}>
              <option value="any">Any</option>
              <option value="mainstream">Mainstream hits</option>
              <option value="hidden-gem">Hidden gems</option>
            </select>
          </label>
          {meta.has_runtime && (
            <label>Max runtime (min)<input type="number" min="30" max="300" placeholder="e.g. 120" value={c.max_runtime} onChange={set("max_runtime")} /></label>
          )}
        </div>
        <div className="row-actions">
          <button className="btn" disabled={busy}>{busy ? "Searching…" : "Find movies"}</button>
          <button type="button" className="btn ghost" onClick={() => { setC(EMPTY); setRes(null); }}>Reset</button>
        </div>
      </form>
      <ErrorBox error={error} />
      {res && (
        <>
          {res.relaxed.length > 0 && (
            <div className="note">Not enough movies matched everything, so we relaxed: <b>{res.relaxed.join(", ")}</b>.</div>
          )}
          {res.items.length ? <Grid items={res.items} showReason={false} /> : <p className="muted">No movies found.</p>}
        </>
      )}
    </>
  );
}
