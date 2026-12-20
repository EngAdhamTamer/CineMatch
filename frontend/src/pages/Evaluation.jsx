import { useEffect, useState } from "react";
import { api } from "../api";
import { APPROACH, ErrorBox, Spinner } from "../components/ui";

const SCEN = {
  hot: ["Returning users", "the model sees all of the user's training ratings"],
  warm: ["New-ish users", "the model sees only each user's 5 earliest ratings"],
  cold: ["Brand-new users", "no ratings at all, only demographics + favourite genres"],
};

function Bar({ value, max, color }) {
  return (
    <div className="bar">
      <i style={{ width: `${(value / max) * 100}%`, background: color }} />
      <span>{value.toFixed(4)}</span>
    </div>
  );
}

const colorFor = (name) => {
  const n = name.toLowerCase();
  if (n.startsWith("hybrid")) return APPROACH.hybrid.color;
  if (n.startsWith("demographic")) return APPROACH.demographic.color;
  if (n.startsWith("knowledge")) return APPROACH.knowledge.color;
  if (n.startsWith("content")) return APPROACH.content.color;
  if (n.startsWith("collaborative")) return APPROACH.cf.color;
  if (n.startsWith("matrix")) return APPROACH.mf.color;
  return "var(--muted)";
};

export default function Evaluation() {
  const [ev, setEv] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => { api.get("/evaluation").then(setEv).catch(setError); }, []);
  if (error) return <ErrorBox error={error} />;
  if (!ev) return <Spinner />;
  const d = ev.dataset;
  const p = ev.protocol;
  const maxR = Math.max(...ev.rating_prediction.map((r) => r.rmse));
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Offline evaluation</h1>
          <p className="muted">{d.name}: {d.users.toLocaleString()} users · {d.movies.toLocaleString()} movies ·{" "}
            {d.ratings.toLocaleString()} ratings · sparsity {(d.sparsity * 100).toFixed(2)}%. Split: {p.split}.
            Relevant = {p.relevant}. Hybrid weights were tuned on {p.tuning_users} users and every number below comes
            from {p.test_users} different test users.</p>
        </div>
      </div>

      <section className="panel">
        <h2>Rating prediction (lower is better)</h2>
        <table className="metrics">
          <thead><tr><th>Model</th><th>RMSE</th><th>MAE</th></tr></thead>
          <tbody>
            {ev.rating_prediction.map((r) => (
              <tr key={r.model}>
                <td>{r.model}</td>
                <td><Bar value={r.rmse} max={maxR} color={colorFor(r.model)} /></td>
                <td>{r.mae.toFixed(4)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      {["hot", "warm", "cold"].map((s) => {
        const rows = ev.ranking[s];
        const mx = (k) => Math.max(...rows.map((r) => r[k])) || 1;
        return (
          <section className="panel" key={s}>
            <h2>Top-{p.k} ranking: {SCEN[s][0]} <span className="muted small">({SCEN[s][1]})</span></h2>
            <table className="metrics">
              <thead><tr><th>Model</th><th>Precision@{p.k}</th><th>Recall@{p.k}</th><th>NDCG@{p.k}</th><th>Coverage</th></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.model} className={r.model.includes("tuned") ? "best" : ""}>
                    <td>{r.model}</td>
                    <td><Bar value={r["precision@10"]} max={mx("precision@10")} color={colorFor(r.model)} /></td>
                    <td><Bar value={r["recall@10"]} max={mx("recall@10")} color={colorFor(r.model)} /></td>
                    <td><Bar value={r["ndcg@10"]} max={mx("ndcg@10")} color={colorFor(r.model)} /></td>
                    <td>{(r.coverage * 100).toFixed(1)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="muted small">Tuned weights:{" "}
              {Object.entries(ev.weights[s]).filter(([, w]) => w > 0).map(([k, w]) => `${APPROACH[k].label} ${Math.round(w * 100)}%`).join(" · ")}
            </p>
          </section>
        );
      })}
    </>
  );
}
