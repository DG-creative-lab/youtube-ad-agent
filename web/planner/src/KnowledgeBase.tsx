import {useEffect, useId, useRef, useState} from 'react';
import {openrouter, RequestError} from './openrouter-session';

export const knowledgeKinds = {product_note: 'Product note', claim: 'Product claim', writing_guidance: 'Writing guidance', preference: 'Human preference', reference: 'Source reference'};
export type KnowledgeRecord = {id: string; version: number; title: string; kind: keyof typeof knowledgeKinds;
  text: string; source_url: string; status: 'proposed' | 'effective' | 'retired'; origin: 'human' | 'agent'; actor_id: string};
export type KnowledgeContext = {schema: string; sources: Pick<KnowledgeRecord, 'id' | 'version' | 'title' | 'kind' | 'text' | 'source_url' | 'status'>[]; omitted: {proposed: number; retired: number; over_budget: number}; omitted_sources?: {id:string;version:number;title:string;reason:string}[]; total: number};
type Listing = {records: KnowledgeRecord[]; history?: KnowledgeRecord[]; can_edit: boolean; scope: {workspace_id: string}};
type Values = Pick<KnowledgeRecord, 'title' | 'kind' | 'text' | 'source_url'>;
type Pending = {store: string; body: Record<string, unknown>};
const pendingKey = 'workspace-knowledge:pending-v1';
const blank: Values = {title: '', kind: 'product_note', text: '', source_url: ''};
const uid = () => crypto.randomUUID().replaceAll('-', '');

export function KnowledgeContextView({context}: {context: KnowledgeContext}) {
  const excluded = context.omitted.proposed + context.omitted.retired + context.omitted.over_budget;
  if (!context.total && !context.sources.length && !excluded && !context.omitted_sources?.length) return null;
  return <details className="chat-evidence knowledge-context">
    <summary>Context for this request · {context.sources.length} reviewed Knowledge {context.sources.length === 1 ? "source" : "sources"}{excluded > 0 && " · " + excluded + " excluded"}</summary>
    <p>{context.sources.length ? "These exact versions were supplied as context. References were not fetched."
      : "No reviewed Knowledge sources were supplied."}</p>
    <ul>{context.sources.map(source => <li key={`${source.id}:${source.version}`}>
      <strong>{source.title}</strong> · {knowledgeKinds[source.kind]} · version {source.version}
      <p className="knowledge-text">{source.text}</p>
      {source.source_url && <p>Reference: <a href={source.source_url} target="_blank" rel="noreferrer">{source.source_url}</a> · Unfetched</p>}
    </li>)}</ul>
    {Boolean(context.omitted_sources?.length) && <details><summary>Inspect excluded sources</summary><ul>{context.omitted_sources?.map(source => <li key={`${source.id}:${source.version}`}>{source.title} · version {source.version} · {source.reason === "over_budget" ? "Beyond context limit" : source.reason === "proposed" ? "Needs review" : "Retired"}</li>)}</ul></details>}
    {excluded > 0 && <p>{context.omitted.proposed} unreviewed · {context.omitted.retired} retired · {context.omitted.over_budget} beyond the context limit.</p>}
  </details>;
}

export function KnowledgeBase({store, disabled, request, onBlocked}: {store: string; disabled: boolean;
  request: <T>(path: string, body?: Record<string, unknown>) => Promise<T>; onBlocked: (blocked: boolean) => void}) {
  const ids = useId();
  const [listing, setListing] = useState<Listing>();
  const [selected, setSelected] = useState<KnowledgeRecord | null>(null);
  const [versions, setVersions] = useState<KnowledgeRecord[]>([]);
  const [values, setValues] = useState<Values>(blank);
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [invalidPending, setInvalidPending] = useState(false);
  const [pending, setPending] = useState<Pending | null>(null);
  const epoch = useRef(0);
  const dirty = editing && JSON.stringify(values) !== JSON.stringify(selected ? {title:selected.title, kind:selected.kind, text:selected.text, source_url:selected.source_url} : blank);
  const blocked = dirty || Boolean(pending) || invalidPending;
  useEffect(() => {onBlocked(blocked);}, [blocked, onBlocked]);
  useEffect(() => () => onBlocked(false), [onBlocked]);
  const readOnly = disabled || busy || !listing?.can_edit || Boolean(pending) || invalidPending;

  function acceptValue<K extends keyof Values>(field: K, value: Values[K], input: HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement) {
    try {
      openrouter.assertSafe(value);
      setValues(previous => ({...previous, [field]:value}));
    } catch (failure) {
      input.value = blank[field];
      setValues(previous => ({...previous, [field]:blank[field]}));
      setError(failure instanceof Error ? failure.message : 'Keep the provider key only in the account field.');
    }
  }

  async function load() {
    const current = ++epoch.current;
    setError('');
    try {
      const data = await request<Listing>('/api/knowledge');
      if (current === epoch.current) setListing(data);
    } catch (failure) {if (current === epoch.current) setError(failure instanceof Error ? failure.message : 'Could not load Knowledge.');}
  }
  useEffect(() => {
    void load();
    try {
      const raw = sessionStorage.getItem(pendingKey);
      if (raw) {
        const saved = JSON.parse(raw);
        if (!saved || typeof saved.store !== 'string' || !saved.body || saved.body.store_id !== saved.store
            || !['save','review','retire'].includes(saved.body.action) || !/^[a-f0-9]{32}$/.test(saved.body.operation_id)) {
          throw new Error('The retained Knowledge request cannot be verified. Discard it before continuing.');
        }
        setPending(saved);
      }
    } catch (failure) {setInvalidPending(true); setError(failure instanceof Error ? failure.message : 'Invalid retained request.');}
    return () => {epoch.current++;};
  }, [store]);

  async function inspect(record: KnowledgeRecord) {
    if (blocked && !window.confirm('Discard unsaved Knowledge edits?')) return;
    const current = ++epoch.current;
    setError(''); setNotice(''); setEditing(false);
    try {
      const data = await request<Listing>(`/api/knowledge?id=${encodeURIComponent(record.id)}`);
      if (current !== epoch.current) return;
      setListing(data); setVersions(data.history ?? []);
      const latest = data.history?.at(-1) ?? record;
      setSelected(latest);
      setValues({title:latest.title, kind:latest.kind, text:latest.text, source_url:latest.source_url});
    } catch (failure) {if (current === epoch.current) setError(failure instanceof Error ? failure.message : 'Could not inspect Knowledge.');}
  }

  async function send(saved: Pending) {
    if (saved.store !== store) {setError('This request belongs to another store or workspace. Recovery is blocked.'); return;}
    setBusy(true); setError(''); setNotice('');
    try {
      const record = await request<KnowledgeRecord>('/api/knowledge', saved.body);
      sessionStorage.removeItem(pendingKey); setPending(null); setEditing(false);
      setSelected(record); setValues({title:record.title, kind:record.kind, text:record.text, source_url:record.source_url});
      setNotice(record.status === 'proposed' ? 'Proposal saved. Review its exact text before use.' : record.status === 'effective' ? 'Reviewed version is available to new requests.' : 'Knowledge retired. Its history is retained.');
      setVersions([]); await load();
    } catch (failure) {
      if (failure instanceof RequestError && failure.status < 500) {
        sessionStorage.removeItem(pendingKey); setPending(null);
      }
      setError(failure instanceof Error ? failure.message : 'The outcome is unavailable. Recover the original request.');
    } finally {setBusy(false);}
  }
  function command(action: 'save' | 'review' | 'retire') {
    if (readOnly || action !== 'save' && dirty) return;
    const body: Record<string, unknown> = {action, id:selected?.id ?? uid(), expected_version:selected?.version ?? 0, operation_id:uid(), store_id:store,
      ...(action === 'save' ? values : {})};
    const saved = {store, body};
    try {
      // A key may have been connected after these values were entered. Check
      // before serializing or retaining the complete original operation.
      openrouter.assertSafe(values);
      openrouter.assertSafe(saved);
    } catch (failure) {
      const safe = {...values};
      for (const field of ['title','text','source_url'] as const) {
        try {openrouter.assertSafe(safe[field]);} catch {safe[field] = '';}
      }
      setValues(safe);
      setError(failure instanceof Error ? failure.message : 'Keep the provider key only in the account field.');
      return;
    }
    epoch.current++;
    try {sessionStorage.setItem(pendingKey, JSON.stringify(saved));}
    catch {setError('Could not retain this request safely. Allow session storage before saving.'); return;}
    setPending(saved); void send(saved);
  }
  return <div className="knowledge-page">
    <header className="campaign"><span className="label">Workspace reference</span>
      <h1 id="page-heading" tabIndex={-1}>Knowledge base</h1>
      <p>Product information and reviewed guidance for your campaign work.</p>
    </header>
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {invalidPending && <p>A retained request is invalid. <button type="button" onClick={() => {sessionStorage.removeItem(pendingKey); setInvalidPending(false); setError('');}}>Discard invalid Knowledge request</button></p>}
    {pending && <section className="command-recovery" aria-label="Knowledge request recovery">
      <p>{pending.store !== store ? 'This request belongs to another store or workspace. Recovery is blocked.' : 'An original Knowledge request is retained. Recover it to check its result.'}</p>
      <button type="button" disabled={busy || disabled || pending.store !== store} onClick={() => void send(pending)}>Recover original Knowledge request</button>
      <button type="button" disabled={busy} onClick={() => {sessionStorage.removeItem(pendingKey); setPending(null);}}>Discard retained Knowledge request</button>
    </section>}
    {!listing && !error ? <p role="status">Loading sources…</p> : !listing ? <p>Knowledge is unavailable. <button type="button" onClick={() => void load()}>Retry Knowledge</button></p> : <>
      <p className="revision">Available in your current workspace. Only reviewed versions inform new requests.</p>
      <div className="knowledge-layout">
        <section aria-labelledby={`${ids}-records`}>
          <h2 id={`${ids}-records`}>Sources and guidance</h2>
          {!listing.records.length && <p>{listing.can_edit
            ? "Start with a product note, such as who your product helps. Save a proposal, then review its wording before using it in new requests."
            : "No sources yet. A workspace editor can add product notes and brand guidance."}</p>}
          {listing.can_edit && <button type="button" disabled={readOnly} onClick={() => {
            if (dirty && !window.confirm('Discard unsaved Knowledge edits?')) return;
            epoch.current++;
            setSelected(null); setValues(blank); setVersions([]); setEditing(true); setNotice(''); setError('');
          }}>Add product or brand material</button>}
          <ul className="knowledge-list">{listing.records.map(record => <li key={record.id}>
            <button type="button" aria-pressed={selected?.id === record.id} disabled={busy || Boolean(pending)} onClick={() => void inspect(record)}>{record.title}</button>
            <small>{knowledgeKinds[record.kind]} · version {record.version} · {record.status === 'effective' ? 'Reviewed' : record.status === 'proposed' ? 'Needs review' : 'Retired'}</small>
          </li>)}</ul>
          {!listing.can_edit && <p>Current access permits inspection only.</p>}
          <button type="button" disabled={busy || blocked} onClick={() => void load()}>Refresh Knowledge list</button>
        </section>
        {(editing || selected || listing.records.length > 0) && <section aria-labelledby={`${ids}-detail`}>
          <h2 id={`${ids}-detail`}>{editing ? selected ? 'Revise Knowledge' : 'Add Knowledge' : selected?.title ?? 'Choose or add material'}</h2>
          {editing ? <form aria-labelledby={`${ids}-detail`} method="post" action="/api/knowledge"
            onInvalid={event => {
              const input=event.target;
              if (input instanceof HTMLInputElement || input instanceof HTMLTextAreaElement) {
                input.setAttribute('aria-invalid','true'); setError(input.validationMessage);
              }
            }} onInput={event => {
              const input=event.target;
              if ((input instanceof HTMLInputElement || input instanceof HTMLTextAreaElement) && input.validity.valid) {
                input.setAttribute('aria-invalid','false'); setError('');
              }
            }} onBlur={event => {
              const input=event.target;
              if ((input instanceof HTMLInputElement || input instanceof HTMLTextAreaElement) && input.matches(':user-invalid')) {
                input.setAttribute('aria-invalid','true'); setError(input.validationMessage);
              }
            }} onSubmit={event => {event.preventDefault(); command('save');}}>
            <label htmlFor={`${ids}-title`}>Title (required)</label>
            <input id={`${ids}-title`} name="title" autoFocus aria-invalid="false" required maxLength={120} value={values.title} onChange={e => acceptValue('title',e.currentTarget.value,e.currentTarget)} disabled={readOnly} />
            <label htmlFor={`${ids}-kind`}>Type</label>
            <select id={`${ids}-kind`} name="kind" value={values.kind} onChange={e => acceptValue('kind',e.currentTarget.value as Values['kind'],e.currentTarget)} disabled={readOnly}>
              {Object.entries(knowledgeKinds).map(([key,label]) => <option key={key} value={key}>{label}</option>)}
            </select>
            <label htmlFor={`${ids}-text`}>Text (required)</label>
            <p id={`${ids}-text-help`}>Up to 4,000 characters. Preferences describe a human choice; they add no measured evidence.</p>
            <textarea id={`${ids}-text`} name="text" aria-invalid="false" required maxLength={4000} aria-describedby={`${ids}-text-help`} value={values.text} onChange={e => acceptValue('text',e.currentTarget.value,e.currentTarget)} disabled={readOnly} />
            <label htmlFor={`${ids}-url`}>Source URL {values.kind === 'reference' ? '(required)' : '(optional)'}</label>
            <p id={`${ids}-url-help`}>Stored as a reference; its contents will not be fetched or verified.</p>
            <input id={`${ids}-url`} name="source_url" aria-invalid="false" type="url" required={values.kind === 'reference'} maxLength={1000} aria-describedby={`${ids}-url-help`} autoCapitalize="none" spellCheck={false} value={values.source_url} onChange={e => acceptValue('source_url',e.currentTarget.value,e.currentTarget)} disabled={readOnly} />
            {dirty && <p>Unsaved Knowledge changes.</p>}
            <div className="package-buttons"><button type="submit" disabled={readOnly}>Save proposal</button>
              <button type="button" disabled={busy || Boolean(pending)} onClick={() => {epoch.current++; setEditing(false); if (selected) setValues({title:selected.title,kind:selected.kind,text:selected.text,source_url:selected.source_url});}}>Discard Knowledge edits</button></div>
          </form> : selected && <>
            <p className="revision">{knowledgeKinds[selected.kind]} · version {selected.version} · {selected.status === 'effective' ? 'Reviewed' : selected.status} · {selected.origin === 'agent' ? 'Agent proposal' : 'Human supplied'}</p>
            <p className="knowledge-text">{selected.text}</p>
            {selected.source_url && <p>Reference: <a href={selected.source_url} target="_blank" rel="noreferrer">{selected.source_url}</a> · Unfetched</p>}
            {selected.status !== 'retired' && <div className="package-buttons">
              <button type="button" disabled={readOnly} onClick={() => {epoch.current++; setEditing(true);}}>Revise Knowledge</button>
              {selected.status === 'proposed' && <button type="button" disabled={readOnly} onClick={() => command('review')}>Review and use version {selected.version}</button>}
              <button type="button" disabled={readOnly} onClick={() => {if (window.confirm('Retire this source from new requests? Its history will remain available.')) command('retire');}}>Retire Knowledge</button>
            </div>}
            {versions.length > 0 && <details><summary>Version history · {versions.length} versions</summary>
              <ol>{versions.map(version => <li key={version.version}><strong>Version {version.version} · {version.status}</strong><p>{version.title}</p><p className="knowledge-text">{version.text}</p><p>{version.source_url || 'No source URL'} · {version.actor_id}</p></li>)}</ol>
            </details>}
          </>}
        </section>}
      </div>
    </>}
  </div>;
}
