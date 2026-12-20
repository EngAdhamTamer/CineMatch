import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth, useMeta } from "../auth";
import { Badge, ErrorBox, Spinner } from "../components/ui";
import { GenrePicker } from "./Register";

const EMPTY = { title: "", year: "", genres: [], overview: "", director: "", cast: "", runtime: "", poster_url: "" };

export default function AddMovie() {
  const { user } = useAuth();
  const meta = useMeta();
  const [f, setF] = useState(EMPTY);
  const [done, setDone] = useState(null);
  const [error, setError] = useState(null);
  if (!meta) return <Spinner />;
  if (!user.is_admin) return <ErrorBox error="Admins only" />;
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    setError(null);
    try {
      const m = await api.post("/movies", {
        ...f, year: f.year ? Number(f.year) : null, runtime: f.runtime ? Number(f.runtime) : null,
        poster_url: f.poster_url || null,
      });
      setDone(m);
      setF(EMPTY);
    } catch (err) {
      setError(err);
    }
  };

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Add a new movie <Badge approach="content">Item cold start</Badge></h1>
          <p className="muted">A new movie has zero ratings, so CF and MF cannot score it. The hybrid still recommends it
            to users whose taste profile matches its content (genres, overview, director, cast), and to users whose
            favourite genres match it.</p>
        </div>
      </div>
      {done && (
        <div className="note">Added <Link to={`/movie/${done.id}`}><b>{done.title}</b></Link>. It is live in the
          recommender now, with no retraining. Check the "New arrivals" row on Home.</div>
      )}
      <form className="panel wizard" onSubmit={submit}>
        <div className="three">
          <label>Title<input value={f.title} onChange={set("title")} required /></label>
          <label>Year<input type="number" value={f.year} onChange={set("year")} min="1890" max="2100" /></label>
          <label>Runtime (min)<input type="number" value={f.runtime} onChange={set("runtime")} min="1" max="600" /></label>
        </div>
        <label>Genres</label>
        <GenrePicker genres={meta.genres} value={f.genres} onChange={(v) => setF({ ...f, genres: v })} />
        <label>Overview<textarea rows={4} value={f.overview} onChange={set("overview")} /></label>
        <div className="three">
          <label>Director<input value={f.director} onChange={set("director")} /></label>
          <label>Cast (comma separated)<input value={f.cast} onChange={set("cast")} /></label>
          <label>Poster URL (optional)<input value={f.poster_url} onChange={set("poster_url")} /></label>
        </div>
        <ErrorBox error={error} />
        <button className="btn" disabled={!f.title || !f.genres.length}>Add movie</button>
      </form>
    </>
  );
}
