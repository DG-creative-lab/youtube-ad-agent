import youtubeLogo from "./assets/youtube-logo.svg?inline";

export type ShortlistArtifact = {id: string; kind: "video_shortlist"; title: string; status: string; request: string; metadata_freshness: string;
  discovery_options?: {query: string | null; country: string | null; language: string | null};
  discovery_plan?: {query: string;country: string | null;language: string | null;query_source: string;caveat: string};
  availability?: string; metadata_reason?: string; metadata_reference?: {source: string};
  brief_revision: number; result: {source: string; source_reference?: string; coverage?: string; caveat?: string;
    metadata_expires_at?: number; fetched_at?: number; usage?: {requests: number; quota_units: number; cache_hits: number; pages: number};
    limits?: {requests: number; pages_per_channel: number; videos: number; seconds: number};
    candidates?: {video_id: string; url: string; title: string; description: string; channel_title: string;
      fetched_at: number; source_reference: string; discovered_from: string[]; fit: number | null; matched_terms: string[];
      chapter_hints: {time: string; text: string; verification: string}[]}[];
    excluded?: {reference: string; status: string}[]}};

const exclusionReasons: Record<string,string> = {
  unavailable_missing_private_deleted_or_inaccessible: "No metadata row returned. Missing, private, deleted and inaccessible cannot be distinguished.",
  unavailable_channel: "No matching channel returned. Check the channel ID or handle.",
  empty_channel: "No uploads returned for this bounded lookup.",
  uploads_unavailable: "No usable uploads playlist returned for this channel.",
  private: "The provider explicitly marked this video private.",
  access_denied: "The provider denied this read. Coverage is incomplete.",
  quota_exhausted: "The metadata request allowance was exhausted. Coverage is incomplete.",
  quota_limit: "This lookup reached its request ceiling. Coverage is incomplete.",
  page_limit: "More upload pages were available beyond this lookup's page ceiling.",
  result_limit: "This lookup reached its video ceiling. Additional videos were not collected.",
  time_limit: "This lookup reached its time ceiling. Coverage is incomplete.",
  unresolved_channel: "This custom or legacy URL is ambiguous. Supply a channel ID or handle.",
  unsupported: "This source format is unsupported; no URL was followed.",
  unavailable: "The metadata request was unavailable; retry only with a new explicit lookup.",
  invalid_response: "The provider response could not be validated.",
  pagination_cycle: "An upload page token repeated. Further pagination was stopped.",
  no_description_overlap: "No task-term overlap in the authored description baseline. This is not a scene-fit judgment.",
  no_search_results: "No videos returned for this query. Try a different query; this is not proof that no suitable video exists.",
  search_page_limit: "Additional search results were available; this lookup collected only its bounded first page.",
};

export function VideoShortlist({artifact, open, onToggle, onRefresh, onForget, onScene, busy=false}: {artifact: ShortlistArtifact; open: boolean; onToggle: (value: boolean) => void;
  onRefresh?: () => void; onForget?: () => void; onScene?:(videoId:string)=>void; busy?: boolean}) {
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
    <p>{live ? "YouTube public metadata · display only. No relevance score or scene verification." : artifact.discovery_plan?.query_source === "agent_proposal" ? "Keyless metadata example. Fictional sources; no live YouTube lookup. Query planning used the campaign model." : "Keyless metadata example. Fictional sources; no live YouTube lookup or model call."} {result.caveat}</p>
    {live && available && <a className="shortlist-attribution" href="https://www.youtube.com/" target="_blank" rel="noreferrer" aria-label="YouTube metadata source">
      <img src={youtubeLogo} alt="YouTube" width="107" height="24" /></a>}
    {!available && <p role="status">Live metadata is {artifact.availability ?? "unavailable"}: {(artifact.metadata_reason ?? "refresh required").replaceAll("_"," ")}.
      The earlier candidate count is unavailable. Reading this reference performs no lookup.</p>}
    {artifact.metadata_freshness === "stale" && <p role="status">Metadata is stale. Prepare a new shortlist to refresh its evidence; the saved artifact remains historical.</p>}
    <details open={open} onToggle={event => onToggle(event.currentTarget.open)}>
      <summary>Inspect sourced shortlist · brief revision {artifact.brief_revision}</summary>
      {artifact.discovery_plan && <p>Discovery query: {artifact.discovery_plan.query}. Country: {artifact.discovery_plan.country ?? "any"}. Language: {artifact.discovery_plan.language ?? "any"}.
        {" "}{artifact.discovery_plan.query_source === "brief_task_baseline" ? "Editable query baseline from the saved product task." : artifact.discovery_plan.query_source === "agent_proposal" ? "Query proposed by the campaign agent from the saved brief." : "Explicit query supplied by the operator."} {artifact.discovery_plan.caveat}</p>}
      {available && typeof result.fetched_at === "number" && <p>{result.source_reference}. Fetched {new Date(result.fetched_at*1000).toISOString()}.</p>}
      {available && result.usage && <p>{live ? `${result.usage.quota_units} locally reserved read units` : `${result.usage.requests} authored requests`} · {result.usage.cache_hits} cache hits · {result.usage.pages} upload pages.
        {live ? " Reservations are our conservative accounting, not Google's credited usage." : " Quota accounting is rehearsed; no real API quota was used."}</p>}
      {available && result.limits && <p>Lookup bounds: {result.limits.requests} requests, {result.limits.pages_per_channel} upload pages per channel,
        {" "}{result.limits.videos} videos, {result.limits.seconds} seconds. Coverage refers to the supplied sources within these bounds, not the entire channel or advertising inventory.</p>}
      {available && <ol>{rows.map(row => <li key={row.video_id}>
        <h3>{row.title}</h3><p>{row.channel_title} · <code>{row.video_id}</code></p>
        {onScene&&<button type="button" disabled={busy||artifact.status!=='current'} onClick={()=>onScene(row.video_id)}>Assess a scene · {row.video_id}</button>}
        <p>Retrieved via: {row.discovered_from.join(", ")}. {live && "This explains retrieval, not relevance or suitability."}</p>
        <p>Video metadata fetched {new Date(row.fetched_at*1000).toISOString()}. {live && "A cache hit retains its original fetch time."}</p>
        <p className="shortlist-description">{row.description}</p>{!live && <p>Independent rules baseline: {row.fit ?? "not evaluated"}.
          Matched task terms: {row.matched_terms.join(", ") || "none"}. Text overlap is not scene fit or intent.</p>}
        <p>{live ? <a href={row.url} target="_blank" rel="noreferrer">Open on YouTube</a> : <>Canonical example URL: <code>{row.url}</code></>}. Source: {row.source_reference}.</p>
        {row.chapter_hints.length > 0 && <ul>{row.chapter_hints.map((hint,index) => <li key={index}>{hint.time} {hint.text} · {hint.verification}</li>)}</ul>}
      </li>)}</ol>}
      {available && exclusions.length > 0 && <><h3>Exclusions and missing evidence</h3><ul>{exclusions.map((row,index) =>
        <li key={index}><code>{row.reference}</code> · {exclusionReasons[row.status] ?? row.status.replaceAll("_", " ")}</li>)}</ul></>}
      {onRefresh && <button type="button" disabled={busy} onClick={onRefresh}>Refresh this shortlist</button>}
      {live && onForget && <><button type="button" disabled={busy} onClick={onForget}>Forget this campaign's live metadata</button>
        <p>Forgetting removes this campaign's cached live captures. The brief and request references remain. Nothing is deleted on YouTube.</p></>}
      <p>{live ? "Metadata lasts at most one hour in this server session. After expiry or restart, refresh is a new lookup using current scope and quota. Suitability has not been evaluated." : "Live ingestion requires explicit API scope and source-use permission."} A shortlist is an internal draft; it grants no asset rights, placement approval or delivery authority.</p>
    </details>
  </article>;
}
