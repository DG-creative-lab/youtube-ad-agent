import {useEffect, useId, useLayoutEffect, useRef, useState} from "react";
import {openrouter, RequestError} from "./openrouter-session";
import {assertStore, editIdentity, editValues, paths, pendingReviewKey, readPending} from "./review-command";
import type {EditableDraft, EditValues, PendingReview, ReviewAction} from "./review-command";
export type Approval = {id: string; actor_id: string; approved_at: string; expires_at: string; policy: string};
export type PackageReview = {package: {campaign_id: string; revision: number; title: string;
  proposed_setup: {objective: string; format: string; budget: string; schedule: string};
  groups: {context: string; title: string; creative_version: string; preview_path: string | null; viewer_path: string}[]};
  fingerprint: string; current_revision: number; blockers: string[]; approval: Approval | null;
  approval_state: {status: string; head_id: string | null; grants: Approval[];
    revocations: {approval_id: string; actor_id: string; revoked_at: number; reason: string}[]};
  public_comparisons?: {creative_ref: string; url: string}[];
  history: {revision: number; fingerprint: string; approved_at: string; snapshot_available: boolean}[]};
export function CampaignReview<D extends EditableDraft>({draft, review, store, disabled, request, onSaved, onReview, onGuard, onReload}: {
  draft: D; review?: PackageReview; store: string; disabled: boolean;
  request: <T>(path: string, body?: Record<string, unknown>) => Promise<T>;
  onSaved: (draft: D) => void; onReview: (review: PackageReview) => void;
  onGuard: (blocked: boolean) => void; onReload: () => void;
}) {
  const goalId = useId();
  const [base, setBase] = useState(draft);
  const [values, setValues] = useState<EditValues>(() => editValues(draft));
  const [restored] = useState(() => {
    try {return {pending: readPending(sessionStorage.getItem(pendingReviewKey)), error: ""};}
    catch (e) {return {pending: null, error: e instanceof Error ? e.message : "Cannot read the retained request."};}
  });
  const [pending, setPending] = useState<PendingReview | null>(restored.pending);
  const [retainedError, setRetainedError] = useState(restored.error);
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [reason, setReason] = useState("");
  const [now, setNow] = useState(Date.now());
  const [historical, setHistorical] = useState<unknown>();
  const dirty = editIdentity(values) !== editIdentity(editValues(base));
  const conflict = base.revision !== draft.revision;
  const expired = !!review?.approval && Date.parse(review.approval.expires_at) <= now;
  const state = expired ? "expired" : review?.approval_state.status ?? "loading";
  const exact = review?.package.revision === draft.revision && review.current_revision === draft.revision;
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  useLayoutEffect(() => () => onGuard(false), []);
  useLayoutEffect(() => {onGuard(dirty || busy || !!pending || !!retainedError);}, [dirty, busy, pending, retainedError]);
  useEffect(() => {
    if (!dirty && !pending && !busy && !retainedError) {setBase(draft); setValues(editValues(draft));}
  }, [draft]);
  useEffect(() => {
    if (expired && review) onReview({...review, approval: null, approval_state: {...review.approval_state, status: "expired"}});
  }, [expired]);
  function update(next: EditValues) {
    try {openrouter.assertSafe(next); setValues(next);}
    catch {setError("Keep the provider key only in the account field. This edit was not retained.");}
  }
  async function refresh() {
    const fresh = await request<D>("/api/campaign");
    onSaved(fresh); setBase(fresh); setValues(editValues(fresh));
    onReview(await request<PackageReview>(`/api/campaign/package?revision=${fresh.revision}`));
  }
  function download(data: unknown, revision: unknown) {
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2) + "\n"], {type: "application/json"}));
    const link = document.createElement("a"); link.href = url;
    link.download = `${draft.campaign_id}-r${revision}-fictional-setup.json`; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  async function execute(command: PendingReview) {
    if (lock.current || disabled) return;
    lock.current = true; setBusy(true); setError(""); setNotice("");
    let acknowledged = false;
    try {
      // Recheck the server currently occupying this origin before replaying anything.
      const current = await request<{commandStore: string}>("/api/mode");
      assertStore(command, current.commandStore, draft.campaign_id);
      assertStore(command, store, draft.campaign_id);
      openrouter.assertSafe(command.body);
      sessionStorage.setItem(pendingReviewKey, JSON.stringify(command));
      setPending(command);
      const result = await request<unknown>(paths[command.action], command.body);
      acknowledged = true;
      sessionStorage.removeItem(pendingReviewKey); setPending(null);
      if (command.action === "export") download(result, command.body.revision);
      await refresh();
      setNotice(command.action === "save" ? "Saved. Unchanged content keeps its revision and approval."
        : command.action === "export" ? "Setup exported for the exact reviewed package."
        : command.action === "revoke" ? "Approval revoked. Existing viewer links keep their own lifecycle." : "Package approved for seven days.");
    } catch (e) {
      if (!acknowledged && e instanceof RequestError && [400,401,403,404,409].includes(e.status)) {
        sessionStorage.removeItem(pendingReviewKey); setPending(null);
        if (e.status === 409) {
          try {
            const fresh = await request<D>("/api/campaign");
            onSaved(fresh);
            onReview(await request<PackageReview>(`/api/campaign/package?revision=${fresh.revision}`));
          } catch { /* Keep the original conflict and the user's edits visible. */ }
        }
      }
      if (acknowledged) setNotice("The command completed. Refresh the saved package before another action.");
      setError(e instanceof Error ? e.message : "The command outcome is unavailable. Recover the original request.");
    } finally {lock.current = false; setBusy(false);}
  }
  function start(action: ReviewAction) {
    if (disabled || busy || pending || retainedError || (action !== "save" && dirty) || conflict) return;
    if (action !== "save" && (!review || !exact)) return;
    const body: Record<string, unknown> = {campaign_id: draft.campaign_id, revision: base.revision,
      store_id: store, operation_id: crypto.randomUUID().replaceAll("-", "")};
    if (action === "save") Object.assign(body, values, {title: values.title.trim(), goal: values.goal.trim()});
    else {
      body.fingerprint = review!.fingerprint;
      if (action === "approve") body.expected_approval_id = review!.approval_state.head_id;
      else body.approval_id = review!.approval?.id;
      if (action === "revoke") body.reason = reason;
    }
    void execute({version: 1, action, store, body});
  }
  const frozen = disabled || busy || !!pending || !!retainedError;
  const blocked = frozen || dirty || conflict || !exact;
  return <section className="campaign-review" aria-labelledby="edit-heading">
    <h3 id="edit-heading">Edit and inspect</h3>
    <p className="revision">Save changes before approving or exporting. Saved revision {draft.revision}.</p>
    {(pending || retainedError) && <div className="command-recovery warning" role="status">
      <p>{retainedError || `The ${pending!.action} request is retained. Recover its original inputs; no replacement is sent automatically.`}</p>
      {pending && <><p className="review-reference">Operation {String(pending.body.operation_id)} · revision {String(pending.body.revision)}</p>
        <button type="button" disabled={busy || disabled || pending.store !== store} onClick={() => void execute(pending)}>Recover original request</button>
        {pending.store !== store && <p>This request belongs to a different store or workspace. Recovery is blocked.</p>}</>}
      <button className="secondary" type="button" disabled={busy} onClick={() => {
        if (!window.confirm("Discard this local recovery record? This does not undo a command that already completed.")) return;
        sessionStorage.removeItem(pendingReviewKey); setPending(null); setRetainedError("");
      }}>Discard recovery record</button>
    </div>}
    <form aria-labelledby="edit-heading" action="/api/campaign/edit" method="post" onSubmit={event => {event.preventDefault(); start("save");}}>
      <fieldset disabled={frozen}>
        <legend>Campaign fields</legend>
        <label>Campaign title<input name="title" required maxLength={120} value={values.title}
          onChange={e => update({...values, title: e.target.value})} /></label>
        <label htmlFor={goalId}>Objective</label><textarea id={goalId} name="goal" required maxLength={2000} value={values.goal}
          onChange={e => update({...values, goal: e.target.value})} />
        <fieldset><legend>Placement assignments</legend>
          <p className="revision">Source titles and provenance stay intact. Change a context or remove a placement.</p>
          {values.placements.map((row, index) => <div className="placement-edit" key={row.id}>
            <span>{row.title}<small>{row.id} · {row.source.replaceAll("_", " ")}</small></span>
            <label>Context for {row.id}<select name={`context-${row.id}`} value={row.creative}
              onChange={e => update({...values, placements: values.placements.map((p,i) => i === index ? {...p, creative: e.target.value} : p)})}>
              {Object.entries(base.brief.contexts).map(([key, context]) => <option key={key} value={key}>{context.title}</option>)}
            </select></label>
            <button className="secondary" type="button" onClick={() => update({...values, placements: values.placements.filter((_,i) => i !== index)})}>Remove {row.id}</button>
          </div>)}
          {!values.placements.length && <p>No placements selected. Use the placement workspace or prepare a draft to add candidates.</p>}
        </fieldset>
        <div className="package-buttons"><button className={dirty ? undefined : "secondary"} type="submit" disabled={conflict}>Save changes</button>
          <button className="secondary" type="button" disabled={!dirty && !conflict} onClick={() => {
            if (window.confirm("Discard these unsaved edits and use the saved campaign fields?")) {setBase(draft); setValues(editValues(draft));}
          }}>Discard edits</button></div>
      </fieldset>
    </form>
    {dirty && <p className="revision warning" role="status">Unsaved changes — approval, export and other campaign actions are blocked.</p>}
    {conflict && <p role="alert" className="error">A newer revision arrived. Your edits are retained. Discard them to inspect the latest package.</p>}
    {notice && <p className={error ? "warning" : "success"} role="status">{notice}</p>}{error && <p className="error" role="alert">{error}</p>}
    {review && <>
      <details className="exact-package"><summary>Exact saved package and fingerprint · revision {review.package.revision}</summary>
        <p className="review-reference">Fingerprint {review.fingerprint}</p>
        <pre data-testid="reviewed-package">{JSON.stringify(review.package, null, 2)}</pre>
      </details>
      <p role="status" className={`approval-status ${state === "approved" ? "success" : "warning"}`}>
        <svg className="nav-icon" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/>
          <path d={state === "approved" ? "m8 12 3 3 5-6" : "M12 7v5m0 4v.1"}/></svg>
        Approval: {state.replaceAll("_", " ")}</p>
      {review.approval && <p>Approved by {review.approval.actor_id}. Expires <time dateTime={review.approval.expires_at}>{new Date(review.approval.expires_at).toLocaleString()}</time>.</p>}
      {!!review.blockers.length && <ul className="revision">{review.blockers.map(b => <li key={b}>{b}</li>)}</ul>}
      <div className="package-buttons">
        {!review.approval && <button type="button" disabled={blocked || !!review.blockers.length}
          onClick={() => start("approve")}>{review.approval_state.head_id ? "Re-approve package" : "Approve package"}</button>}
        <button type="button" disabled={blocked || !review.approval || expired} onClick={() => start("export")}>Export setup</button>
        <button className="secondary" type="button" disabled={frozen || dirty} onClick={onReload}>Refresh approval status</button>
      </div>
      {review.approval && <form aria-label="Revoke approval" onSubmit={e => {e.preventDefault(); start("revoke");}}>
        <label>Revocation reason (optional)<input name="reason" maxLength={500} value={reason} disabled={frozen} onChange={e => setReason(e.target.value)} /></label>
        <button className="secondary" type="submit" disabled={blocked}>Revoke approval</button>
      </form>}
      {!!review.approval_state.grants.length && <details><summary>Approval generations and revocations</summary>
        {review.approval_state.grants.map(grant => <div key={grant.id}>
          <p className="review-reference">{grant.id} · {grant.actor_id} · {new Date(grant.approved_at).toLocaleString()} → {new Date(grant.expires_at).toLocaleString()}</p>
          {review.approval_state.revocations.filter(r => r.approval_id === grant.id).map(r => <p key={r.approval_id}>Revoked by {r.actor_id}{r.reason ? `: ${r.reason}` : "."}</p>)}
          <button className="secondary" type="button" onClick={() => void request<unknown>(`/api/campaign/package?revision=${review.package.revision}&approval=${review.fingerprint}&approval_id=${grant.id}`)
            .then(setHistorical).catch(e => setError(String(e)))}>Inspect historical approval {grant.id.slice(0,8)}</button>
        </div>)}
        {historical !== undefined && <pre className="approval-snapshot">{JSON.stringify(historical, null, 2)}</pre>}
      </details>}
    </>}
  </section>;
}
