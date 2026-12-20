import { Link } from "react-router-dom";
import { useMeta } from "../auth";
import { APPROACH } from "./ui";

const STAGE_LABEL = { cold: "Cold start", warm: "Warming up", hot: "Fully personalised" };

export default function StageBanner({ data, dirty, onRefresh }) {
  const meta = useMeta();
  const hot = meta?.hot_threshold || 20;
  const pct = Math.min(100, Math.round((data.n_ratings / hot) * 100));
  const weights = Object.entries(data.weights).filter(([, w]) => w > 0).sort((a, b) => b[1] - a[1]);
  return (
    <div className={`stage panel stage-${data.stage}`}>
      <div className="stage-top">
        <div>
          <div className="stage-name">
            <span className="stage-dot" /> {STAGE_LABEL[data.stage]} <span className="muted">· {data.n_ratings} ratings</span>
          </div>
          <p className="muted small">{data.stage_info}</p>
        </div>
        <div className="stage-actions">
          {dirty && <button className="btn sm" onClick={onRefresh}>Refresh recommendations</button>}
          {data.stage !== "hot" && <Link className="btn ghost sm" to="/onboarding">Rate more movies</Link>}
        </div>
      </div>
      {data.stage !== "hot" && (
        <div className="progress" title={`${hot} ratings unlock the full hybrid`}>
          <div style={{ width: `${pct}%` }} />
          <span>{data.n_ratings}/{hot} ratings until the full hybrid</span>
        </div>
      )}
      <div className="weights">
        <span className="muted small">Hybrid weights:</span>
        {weights.map(([k, w]) => (
          <span key={k} className="weight" style={{ "--b": APPROACH[k].color }}>
            <i style={{ width: `${w * 100}%` }} />
            <b>{APPROACH[k].label}</b> {Math.round(w * 100)}%
          </span>
        ))}
      </div>
    </div>
  );
}
