import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import StageBanner from "../components/StageBanner";
import { ErrorBox, Row, Spinner } from "../components/ui";

export default function Home() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [dirty, setDirty] = useState(false);

  const load = useCallback(() => {
    setDirty(false);
    api.get("/recommendations/home").then(setData).catch(setError);
  }, []);
  useEffect(load, [load]);

  if (error) return <ErrorBox error={error} />;
  if (!data) return <Spinner text="Finding movies for you…" />;
  return (
    <>
      <StageBanner data={data} dirty={dirty} onRefresh={load} />
      {data.rows.map(({ key, ...row }) => (
        <Row key={key} {...row} onRated={() => setDirty(true)} />
      ))}
    </>
  );
}
