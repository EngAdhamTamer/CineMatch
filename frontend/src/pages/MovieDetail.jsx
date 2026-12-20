import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "../api";
import { Badge, ErrorBox, Poster, Row, Spinner, Stars } from "../components/ui";

export default function MovieDetail() {
  const { id } = useParams();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    setData(null);
    window.scrollTo(0, 0);
    api.get(`/movies/${id}`).then(setData).catch(setError);
  }, [id]);

  if (error) return <ErrorBox error={error} />;
  if (!data) return <Spinner />;
  const m = data.movie;
  return (
    <>
      <div className="detail panel">
        <Poster movie={m} size="lg" />
        <div className="detail-info">
          <h1>{m.title} {m.year && <span className="muted">({m.year})</span>}</h1>
          <div className="chips static">
            {m.genres.map((g) => <span key={g} className="chip on">{g}</span>)}
            {m.is_new && <span className="chip new">New arrival</span>}
            {m.certification && <span className="chip cert">Rated {m.certification}</span>}
            {m.family_friendly && <span className="chip family">Family friendly</span>}
            {m.collection === "egyptian" && <span className="chip cert">Egyptian cinema</span>}
            {m.collection === "recent" && <span className="chip cert">Not rated yet · cold-start item</span>}
          </div>
          <div className="facts">
            <div><b>{m.avg_rating != null ? m.avg_rating.toFixed(2) : "–"}</b><span>avg rating</span></div>
            <div><b>{m.num_ratings.toLocaleString()}</b><span>ratings</span></div>
            {m.runtime && <div><b>{m.runtime} min</b><span>runtime</span></div>}
            {data.predicted_rating && (
              <div className="predicted" title="Explicit matrix factorization: mu + b_u + b_i + p_u . q_i">
                <b>★ {data.predicted_rating.toFixed(1)}</b><span>predicted for you (MF)</span>
              </div>
            )}
          </div>
          {m.overview && <p className="overview">{m.overview}</p>}
          {m.director && <p><span className="muted">Director:</span> {m.director}</p>}
          {m.cast && <p><span className="muted">Cast:</span> {m.cast}</p>}
          {m.tags?.length > 0 && (
            <p className="tags"><span className="muted">MovieLens tags:</span> {m.tags.map((t) => <span key={t}>{t}</span>)}</p>
          )}
          <div className="your-rating">
            <span className="muted">Your rating</span>
            <Stars movieId={m.id} value={m.user_rating} size={28} />
          </div>
          {m.is_new && (
            <p className="note">
              <Badge approach="content">Item cold start</Badge> Nobody has rated this movie yet, so collaborative
              filtering and matrix factorization know nothing about it. It is recommended through its content
              (genres, overview, credits) and knowledge-based rules until people rate it.
            </p>
          )}
        </div>
      </div>
      {data.similar?.length > 0 && (
        <Row title="More like this" approach="content" subtitle="Cosine similarity of TF-IDF content vectors" items={data.similar} />
      )}
      {data.also_liked?.length > 0 && (
        <Row title="People who liked this also liked" approach="cf" subtitle="Item-item adjusted-cosine neighbours" items={data.also_liked} />
      )}
    </>
  );
}
