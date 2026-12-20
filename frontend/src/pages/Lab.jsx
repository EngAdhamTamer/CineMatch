import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import StageBanner from "../components/StageBanner";
import { APPROACH, Badge, ErrorBox, Poster, Spinner } from "../components/ui";

function Contribution({ c }) {
  if (!c) return null;
  const parts = Object.entries(c).filter(([, v]) => v !== 0);
  const total = parts.reduce((s, [, v]) => s + Math.abs(v), 0) || 1;
  return (
    <div className="contrib" title={parts.map(([k, v]) => `${APPROACH[k].label}: ${v > 0 ? "+" : ""}${v}`).join("\n")}>
      {parts.map(([k, v]) => (
        <i key={k} style={{ width: `${(Math.abs(v) / total) * 100}%`, background: APPROACH[k].color, opacity: v < 0 ? 0.35 : 1 }} />
      ))}
    </div>
  );
}

function Column({ title, approach, weight, note, items, hybrid }) {
  return (
    <div className="lab-col panel">
      <div className="lab-head">
        <Badge approach={approach}>{title}</Badge>
        {weight != null && <span className="muted small">weight {Math.round(weight * 100)}%</span>}
      </div>
      {note && <p className="muted small">{note}</p>}
      <ol>
        {items.map((m) => (
          <li key={m.id}>
            <Link to={`/movie/${m.id}`} className="lab-item">
              <Poster movie={m} size="xs" />
              <div>
                <div className="lab-title">{m.title} <span className="muted">{m.year}</span></div>
                <div className="muted small">{m.reason}</div>
                {hybrid && <Contribution c={m.contributions} />}
              </div>
            </Link>
          </li>
        ))}
      </ol>
    </div>
  );
}

export default function Lab() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => { api.get("/recommendations/lab").then(setData).catch(setError); }, []);
  if (error) return <ErrorBox error={error} />;
  if (!data) return <Spinner text="Running all five recommenders…" />;
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Approach Lab</h1>
          <p className="muted">The top 10 from each of the five approaches for <b>your</b> profile, next to the hybrid
            that blends them. The coloured bar under each hybrid pick shows how much each approach contributed to it.</p>
        </div>
      </div>
      <StageBanner data={data} />
      <div className="lab">
        <Column title="Hybrid" approach="hybrid" items={data.hybrid} hybrid />
        {data.approaches.map((a) => (
          <Column key={a.key} title={a.label} approach={a.key} weight={a.weight} note={a.note} items={a.items} />
        ))}
      </div>
    </>
  );
}
