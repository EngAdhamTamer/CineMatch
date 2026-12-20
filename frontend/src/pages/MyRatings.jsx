import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { ErrorBox, Grid, Spinner } from "../components/ui";

export default function MyRatings() {
  const [items, setItems] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => { api.get("/ratings").then(setItems).catch(setError); }, []);
  if (error) return <ErrorBox error={error} />;
  if (!items) return <Spinner />;
  const avg = items.length ? items.reduce((s, m) => s + m.user_rating, 0) / items.length : 0;
  return (
    <>
      <div className="page-head">
        <div>
          <h1>My ratings</h1>
          <p className="muted">{items.length} movies rated{items.length ? ` · your average ${avg.toFixed(2)} ★` : ""}</p>
        </div>
      </div>
      {items.length ? <Grid items={items} showReason={false} /> : (
        <p className="muted">You have not rated anything yet. <Link to="/onboarding">Start rating</Link></p>
      )}
    </>
  );
}
