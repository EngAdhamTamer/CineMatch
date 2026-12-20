import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useMeta } from "../auth";
import { ErrorBox, Grid, Spinner } from "../components/ui";

export default function Browse() {
  const meta = useMeta();
  const [params, setParams] = useSearchParams();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [q, setQ] = useState(params.get("q") || "");
  const genre = params.get("genre") || "";
  const sort = params.get("sort") || "popular";
  const page = Number(params.get("page") || 1);
  const family = params.get("family") === "1";
  const collection = params.get("collection") || "";

  const update = (patch) => {
    const next = { q: params.get("q") || "", genre, sort, family: family ? "1" : "", collection, page: 1, ...patch };
    setParams(Object.fromEntries(Object.entries(next).filter(([, v]) => v !== "" && v != null)));
  };

  useEffect(() => {
    setData(null);
    const qs = new URLSearchParams({ q: params.get("q") || "", genre, sort, page, page_size: 24 });
    if (family) qs.set("family", "true");
    if (collection) qs.set("collection", collection);
    api.get(`/movies?${qs}`).then(setData).catch(setError);
  }, [params]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <>
      <div className="page-head">
        <h1>Browse {meta?.stats?.movies?.toLocaleString()} movies</h1>
      </div>
      <form className="filters" onSubmit={(e) => { e.preventDefault(); update({ q }); }}>
        <input className="search" placeholder="Search title, director or actor…" value={q} onChange={(e) => setQ(e.target.value)} />
        <select value={genre} onChange={(e) => update({ genre: e.target.value })}>
          <option value="">All genres</option>
          {meta?.genres.map((g) => <option key={g}>{g}</option>)}
        </select>
        <select value={collection} onChange={(e) => update({ collection: e.target.value })}>
          <option value="">All movies</option>
          <option value="movielens">MovieLens classics (≤ 2000)</option>
          <option value="recent">New releases (after 2000)</option>
          <option value="egyptian">Egyptian cinema</option>
        </select>
        <select value={sort} onChange={(e) => update({ sort: e.target.value })}>
          <option value="popular">Most rated</option>
          <option value="rating">
            {collection === "recent" || collection === "egyptian" ? "Highest rated (TMDB score)" : "Highest rated (50+ ratings)"}
          </option>
          <option value="newest">Newest</option>
          <option value="oldest">Oldest</option>
          <option value="title">Title A–Z</option>
        </select>
        <label className="check">
          <input type="checkbox" checked={family} onChange={(e) => update({ family: e.target.checked ? "1" : "" })} />
          Family friendly
        </label>
        <button className="btn">Search</button>
      </form>
      <ErrorBox error={error} />
      {!data ? <Spinner /> : (
        <>
          <p className="muted small">{data.total.toLocaleString()} movies</p>
          <Grid items={data.items} />
          <div className="pager">
            <button className="btn ghost sm" disabled={page <= 1} onClick={() => update({ page: page - 1, q: params.get("q") || "" })}>← Prev</button>
            <span className="muted">Page {data.page} of {data.pages}</span>
            <button className="btn ghost sm" disabled={page >= data.pages} onClick={() => update({ page: page + 1, q: params.get("q") || "" })}>Next →</button>
          </div>
        </>
      )}
    </>
  );
}
