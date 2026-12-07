export type ShortlistArtifact = {id: string; kind: "video_shortlist"; title: string; status: string; request: string; metadata_freshness: string;
  availability?: string; metadata_reason?: string; metadata_reference?: {source: string};
  brief_revision: number; result: {source: string; source_reference?: string; coverage?: string; caveat?: string;
    metadata_expires_at?: number; fetched_at?: number; usage?: {requests: number; quota_units: number; cache_hits: number; pages: number};
    candidates?: {video_id: string; url: string; title: string; description: string; channel_title: string;
      fetched_at: number; source_reference: string; fit: number | null; matched_terms: string[];
      chapter_hints: {time: string; text: string; verification: string}[]}[];
    excluded?: {reference: string; status: string}[]}};

export function VideoShortlist({artifact, open, onToggle, onRefresh, onForget, busy=false}: {artifact: ShortlistArtifact; open: boolean; onToggle: (value: boolean) => void;
  onRefresh?: () => void; onForget?: () => void; busy?: boolean}) {
  const result = artifact.result;
  const live = result.source === "youtube_api";
  const available = !live || artifact.availability === "available";
  const rows = result.candidates ?? [];
  const exclusions = result.excluded ?? [];
  return <article className="shortlist-receipt" aria-label="Saved shortlist receipt">
    <p><strong>Shortlist request</strong> · {artifact.request}</p>
    <p><strong>{available ? `Saved ${rows.length} ${live ? "retrieved" : "authored"} candidates` : "Saved live shortlist reference"}</strong> · {artifact.status}
      {available && <> · {result.coverage === "complete_for_bounded_inputs" ? "Bounded inputs covered" : "Partial coverage"}</>}.
      {artifact.status === "stale" && " The brief or its reviewed sources changed; prepare a new shortlist before using this one."}</p>
    <p>{live ? "YouTube public metadata · display only. No relevance score or scene verification." : "Keyless metadata example. Fictional sources; no live YouTube lookup or model call."} {result.caveat}</p>
    {!available && <p role="status">Live metadata is {artifact.availability ?? "unavailable"}: {(artifact.metadata_reason ?? "refresh required").replaceAll("_"," ")}.
      The earlier candidate count is unavailable. Reading this reference performs no lookup.</p>}
    {artifact.metadata_freshness === "stale" && <p role="status">Metadata is stale. Prepare a new shortlist to refresh its evidence; the saved artifact remains historical.</p>}
    <details open={open} onToggle={event => onToggle(event.currentTarget.open)}>
      <summary>Inspect sourced shortlist · brief revision {artifact.brief_revision}</summary>
      {available && typeof result.fetched_at === "number" && <p>{result.source_reference}. Fetched {new Date(result.fetched_at*1000).toISOString()}.</p>}
      {available && result.usage && <p>{live ? `${result.usage.quota_units} locally reserved read units` : `${result.usage.requests} authored requests`} · {result.usage.cache_hits} cache hits · {result.usage.pages} upload pages.
        {live ? " Reservations are our conservative accounting, not Google's credited usage." : " Quota accounting is rehearsed; no real API quota was used."}</p>}
      {available && <ol>{rows.map(row => <li key={row.video_id}>
        <h3>{row.title}</h3><p>{row.channel_title} · <code>{row.video_id}</code></p>
        <p className="shortlist-description">{row.description}</p>{!live && <p>Independent rules baseline: {row.fit ?? "not evaluated"}.
          Matched task terms: {row.matched_terms.join(", ") || "none"}. Text overlap is not scene fit or intent.</p>}
        <p>{live ? <a href={row.url} target="_blank" rel="noreferrer">Open on YouTube</a> : <>Canonical example URL: <code>{row.url}</code></>}. Source: {row.source_reference}.</p>
        {row.chapter_hints.length > 0 && <ul>{row.chapter_hints.map((hint,index) => <li key={index}>{hint.time} {hint.text} · {hint.verification}</li>)}</ul>}
      </li>)}</ol>}
      {available && exclusions.length > 0 && <><h3>Exclusions and missing evidence</h3><ul>{exclusions.map((row,index) =>
        <li key={index}><code>{row.reference}</code> · {row.status.replaceAll("_", " ")}</li>)}</ul></>}
      {onRefresh && <button type="button" disabled={busy} onClick={onRefresh}>Refresh this shortlist</button>}
      {live && onForget && <><button type="button" disabled={busy} onClick={onForget}>Forget this campaign's live metadata</button>
        <p>Forgetting removes this campaign's cached live captures. The brief and request references remain. Nothing is deleted on YouTube.</p></>}
      <p>{live ? "Metadata lasts at most one hour in this server session. After expiry or restart, refresh is a new lookup using current scope and quota. Suitability has not been evaluated." : "Live ingestion requires explicit API scope and source-use permission."} A shortlist is an internal draft; it grants no asset rights, placement approval or delivery authority.</p>
    </details>
  </article>;
}
