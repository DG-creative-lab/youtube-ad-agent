export type ShortlistArtifact = {id: string; kind: "video_shortlist"; title: string; status: string; request: string; metadata_freshness: string;
  brief_revision: number; result: {source: string; source_reference: string; coverage: string; caveat: string;
    fetched_at: number; usage: {requests: number; quota_units: number; cache_hits: number; pages: number};
    candidates: {video_id: string; url: string; title: string; description: string; channel_title: string;
      fetched_at: number; source_reference: string; fit: number | null; matched_terms: string[];
      chapter_hints: {time: string; text: string; verification: string}[]}[];
    excluded: {reference: string; status: string}[]}};

export function VideoShortlist({artifact, open, onToggle}: {artifact: ShortlistArtifact; open: boolean; onToggle: (value: boolean) => void}) {
  const result = artifact.result;
  return <article className="shortlist-receipt" aria-label="Saved shortlist receipt">
    <p><strong>Shortlist request</strong> · {artifact.request}</p>
    <p><strong>Saved {result.candidates.length} authored candidates</strong> · {artifact.status} · {result.coverage === "complete_for_bounded_inputs" ? "Bounded inputs covered" : "Partial coverage"}.
      {artifact.status === "stale" && " The brief or its reviewed sources changed; prepare a new shortlist before using this one."}</p>
    <p>Keyless metadata example. Fictional sources; no live YouTube lookup or model call. {result.caveat}</p>
    {artifact.metadata_freshness === "stale" && <p role="status">Metadata is stale. Prepare a new shortlist to refresh its evidence; the saved artifact remains historical.</p>}
    <details open={open} onToggle={event => onToggle(event.currentTarget.open)}>
      <summary>Inspect sourced shortlist · brief revision {artifact.brief_revision}</summary>
      <p>{result.source_reference}. Fetched {new Date(result.fetched_at*1000).toISOString()}.</p>
      <p>{result.usage.requests} authored requests · {result.usage.cache_hits} cache hits · {result.usage.pages} upload pages.
        Quota accounting is rehearsed; no real API quota was used.</p>
      <ol>{result.candidates.map(row => <li key={row.video_id}>
        <h3>{row.title}</h3><p>{row.channel_title} · <code>{row.video_id}</code></p>
        <p>{row.description}</p><p>Independent rules baseline: {row.fit ?? "not evaluated"}.
          Matched task terms: {row.matched_terms.join(", ") || "none"}. Text overlap is not scene fit or intent.</p>
        <p>Canonical example URL: <code>{row.url}</code>. Source: {row.source_reference}.</p>
        {row.chapter_hints.length > 0 && <ul>{row.chapter_hints.map((hint,index) => <li key={index}>{hint.time} {hint.text} · {hint.verification}</li>)}</ul>}
      </li>)}</ol>
      {result.excluded.length > 0 && <><h3>Exclusions and missing evidence</h3><ul>{result.excluded.map((row,index) =>
        <li key={index}><code>{row.reference}</code> · {row.status.replaceAll("_", " ")}</li>)}</ul></>}
      <p>Live ingestion awaits explicit API scope, source-use permission and erasable metadata retention. A shortlist is an internal draft; it grants no asset rights, placement approval or delivery authority.</p>
    </details>
  </article>;
}
