import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { useMeta } from "../auth";
import { ErrorBox, Grid, Spinner } from "../components/ui";

export default function Onboarding() {
  const meta = useMeta();
  const nav = useNavigate();
  const [data, setData] = useState(null);
  const [rated, setRated] = useState(new Set());
  const [error, setError] = useState(null);

  const load = () =>
    api.get("/recommendations/onboarding").then((d) => {
      setData(d);
      setRated(new Set());
    }).catch(setError);
  useEffect(() => { load(); }, []);

  if (error) return <ErrorBox error={error} />;
  if (!data) return <Spinner />;
  const hot = meta?.hot_threshold || 20;
  const count = data.n_ratings + rated.size;
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Rate a few movies you've seen</h1>
          <p className="muted">
            These are well-known movies that people in your demographic group liked, spread across your favourite
            genres. Each rating improves your recommendations: content-based and CF start from the first one, and
            matrix factorization joins at {hot} ratings. Skip any you haven't seen.
          </p>
        </div>
        <div className="head-actions">
          <span className="counter">{count} rated</span>
          <button className="btn ghost" onClick={load}>Show other movies</button>
          <button className="btn" onClick={() => nav("/")}>{count ? "See my recommendations →" : "Skip for now →"}</button>
        </div>
      </div>
      <Grid items={data.items} showReason={false}
        onRated={(v, id) => setRated((s) => {
          const n = new Set(s);
          v ? n.add(id) : n.delete(id);
          return n;
        })} />
    </>
  );
}
