import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";

export const APPROACH = {
  hybrid: { label: "Hybrid", color: "var(--c-hybrid)" },
  demographic: { label: "Demographic", color: "var(--c-demo)" },
  knowledge: { label: "Knowledge-based", color: "var(--c-know)" },
  content: { label: "Content-based", color: "var(--c-content)" },
  cf: { label: "Collaborative", color: "var(--c-cf)" },
  mf: { label: "Matrix factorization", color: "var(--c-mf)" },
};

export function Badge({ approach, children }) {
  const a = APPROACH[approach] || { label: approach, color: "var(--muted)" };
  return (
    <span className="badge" style={{ "--b": a.color }}>
      {children || a.label}
    </span>
  );
}

const PALETTES = [
  ["#ff6b4a", "#7a1f3d"], ["#3a7bd5", "#1c1f4a"], ["#11998e", "#0b3d3a"], ["#f7971e", "#6b2e0c"],
  ["#8e2de2", "#2a0c4e"], ["#ee0979", "#4a0b2a"], ["#00b4db", "#083a4f"], ["#c79a3b", "#3b2a0c"],
];

function hash(s) {
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) | 0;
  return Math.abs(h);
}

export function Poster({ movie, size = "md" }) {
  const [broken, setBroken] = useState(false);
  if (movie.poster_url && !broken) {
    return <img className={`poster ${size}`} src={movie.poster_url} alt={movie.title} loading="lazy" onError={() => setBroken(true)} />;
  }
  const [a, b] = PALETTES[hash(movie.genres?.[0] || movie.title) % PALETTES.length];
  return (
    <div className={`poster gen ${size}`} style={{ background: `linear-gradient(160deg, ${a}, ${b})` }}>
      <span className="gen-genre">{movie.genres?.[0]}</span>
      <span className="gen-title">{movie.title}</span>
      <span className="gen-year">{movie.year || ""}</span>
    </div>
  );
}

export function Stars({ movieId, value, onChange, size = 18 }) {
  const [hover, setHover] = useState(0);
  const [current, setCurrent] = useState(value || 0);
  const [busy, setBusy] = useState(false);
  const set = async (v, e) => {
    e.preventDefault();
    e.stopPropagation();
    if (busy) return;
    setBusy(true);
    try {
      if (v === current) {
        await api.del(`/ratings/${movieId}`);
        setCurrent(0);
        onChange?.(0);
      } else {
        await api.put(`/ratings/${movieId}`, { rating: v });
        setCurrent(v);
        onChange?.(v);
      }
    } finally {
      setBusy(false);
    }
  };
  const shown = hover || current;
  return (
    <div className="stars" onMouseLeave={() => setHover(0)} title={current ? "Click the same star to remove" : "Rate"}>
      {[1, 2, 3, 4, 5].map((i) => (
        <button key={i} type="button" className={i <= shown ? "on" : ""} style={{ fontSize: size }}
          onMouseEnter={() => setHover(i)} onClick={(e) => set(i, e)} aria-label={`${i} stars`}>
          ★
        </button>
      ))}
    </div>
  );
}

export function MovieCard({ movie, onRated, showReason = true }) {
  return (
    <Link to={`/movie/${movie.id}`} className="card">
      <div className="card-poster">
        <Poster movie={movie} />
        {movie.is_new && <span className="new-pill">NEW</span>}
        {movie.avg_rating != null && <span className="avg-pill">★ {movie.avg_rating.toFixed(1)}</span>}
      </div>
      <div className="card-body">
        <div className="card-title" title={movie.title}>{movie.title}</div>
        <div className="card-sub">
          {movie.year || "—"} · {movie.genres.slice(0, 2).join(", ")}
        </div>
        {showReason && movie.reason && (
          <div className="card-reason" style={{ "--b": APPROACH[movie.approach]?.color || "var(--muted)" }}>
            {movie.reason}
          </div>
        )}
        <Stars movieId={movie.id} value={movie.user_rating} onChange={(v) => onRated?.(v, movie.id)} size={16} />
      </div>
    </Link>
  );
}

export function Row({ title, subtitle, approach, items, onRated }) {
  return (
    <section className="row">
      <div className="row-head">
        <h2>{title}</h2>
        {approach && <Badge approach={approach} />}
        {subtitle && <span className="muted small">{subtitle}</span>}
      </div>
      <div className="row-scroll">
        {items.map((m) => (
          <MovieCard key={m.id} movie={m} onRated={onRated} />
        ))}
      </div>
    </section>
  );
}

export function Grid({ items, onRated, showReason }) {
  return (
    <div className="grid">
      {items.map((m) => (
        <MovieCard key={m.id} movie={m} onRated={onRated} showReason={showReason} />
      ))}
    </div>
  );
}

export const Spinner = ({ text = "Loading…" }) => (
  <div className="spinner">
    <span className="dot" />
    {text}
  </div>
);

export const ErrorBox = ({ error }) => (error ? <div className="error">{String(error.message || error)}</div> : null);
