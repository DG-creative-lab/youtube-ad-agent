import {useEffect, useId, useMemo, useRef, useState} from "react";
import {CampaignChat} from "./CampaignChat";
import type {Conversation} from "./CampaignChat";
import {openrouter} from "./openrouter-session";
import type {Selection} from "./openrouter-session";
import {OpenRouterAccount} from "./OpenRouterAccount";
import {intakeSession, newIntakeConversation} from "./intake-session";
import {VideoShortlist} from "./VideoShortlist";
import type {ShortlistArtifact} from "./VideoShortlist";

type Summary = {campaign_id: string; session_id: string; title: string; revision: number};
type View = {initial_session_id: string; conversations: {id: string; title: string; model: string}[]; mode?: string; model?: string; context_changed?: boolean; draft: {campaign_id: string; revision: number; brief: {title: string; task: string; constraints: Record<string,unknown>}; preparation_drafts: {id: string; title: string; status: string}[]}; conversation: Conversation | null; campaigns: Summary[]; store_id: string; run?: {run_id: string; status: string} | null; initial_request?: {request: string; run_id: string} | null};
type Pending = {sourceStore: string; campaign: string; body: Record<string,unknown>; provider?: boolean; kind?: "shortlist"};
const pendingKey = "campaign-intake:pending-v1";
const path = (id: string) => "/api/campaign/intake" + (id ? "/" + encodeURIComponent(id) : "");

export function CampaignIntakeChat({sourceStore, request}: {sourceStore: string; request: <T>(path: string, body?: Record<string,unknown>) => Promise<T>}) {
  const id = useId();
  const [campaign, setCampaign] = useState(() => new URLSearchParams(location.search).get("campaign") ?? "");
  const [conversationId, setConversationId] = useState(() => new URLSearchParams(location.search).get("conversation") ?? "");
  const [freshConversation, setFreshConversation] = useState<string | null>(null);
  const [freshNonce, setFreshNonce] = useState<string | null>(null);
  const [view, setView] = useState<View>();
  const [campaigns, setCampaigns] = useState<Summary[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [pending, setPending] = useState<Pending | null>(() => {
    try { const raw = sessionStorage.getItem(pendingKey); return raw ? JSON.parse(raw) as Pending : null; }
    catch { return null; }
  });
  const [inspect, setInspect] = useState(false);
  const [shortlistOpen, setShortlistOpen] = useState<string | null>(null);
  const shortlists = (view?.draft.preparation_drafts ?? []).filter(item => "kind" in item && item.kind === "video_shortlist") as ShortlistArtifact[];
  const [preparation, setPreparation] = useState("simulated");
  const mismatch = Boolean(pending && (pending.sourceStore !== sourceStore
    || (view && pending.campaign === view.draft.campaign_id && pending.body?.store_id !== view.store_id)));
  const campaignMismatch = Boolean(pending && pending.campaign !== campaign);
  const retainedConversation = pending?.sourceStore === sourceStore && !campaignMismatch && pending?.provider
    && typeof pending.body?.conversation_id === "string" && /^[0-9a-f]{32}$/.test(pending.body.conversation_id)
    ? pending.body.conversation_id : undefined;
  const recoveryConversation = !freshConversation && retainedConversation !== conversationId ? retainedConversation : undefined;
  const recoveryStore = recoveryConversation ? pending?.body?.store_id : undefined;
  const pendingConversation = view?.draft.campaign_id === campaign && pending?.body?.store_id === view.store_id
    ? retainedConversation : undefined;
  const activeConversation = freshConversation ?? pendingConversation ?? (conversationId || view?.conversation?.id);
  // Original conversations retain their pre-upgrade credential namespace.
  const credentialConversation = activeConversation && activeConversation !== (view?.initial_session_id ?? campaign.replace(/^campaign-/, "")) ? activeConversation : undefined;
  const session = useMemo(() => campaign ? intakeSession(campaign, sourceStore, credentialConversation) : null, [campaign, sourceStore, credentialConversation]);
  const epoch = useRef(0);
  const transcript = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!session) return;
    const clear = () => session.clear();
    window.addEventListener("pagehide", clear);
    window.addEventListener("pageshow", clear);
    return () => {clear(); window.removeEventListener("pagehide", clear); window.removeEventListener("pageshow", clear);};
  }, [session]);

  useEffect(() => {
    if (!freshConversation && (!pendingConversation || view?.conversation?.id === pendingConversation))
      session?.hydrate(view?.conversation?.settings as Partial<Selection> | undefined);
  }, [session, view?.conversation, freshConversation, pendingConversation]);

  useEffect(() => {
    const current = ++epoch.current;
    setView(undefined); setError("");
    void request<{campaigns: Summary[]}>(path("")).then(result => {if (epoch.current === current) setCampaigns(result.campaigns);}).catch(() => {if (epoch.current === current) setError("Could not load saved campaigns. Retry opening the conversation.");});
    if (campaign) void (async () => {
      let result = await request<View>(path(campaign) + (conversationId ? "?conversation=" + encodeURIComponent(conversationId) : ""));
      if (result.draft.campaign_id !== campaign) throw new Error("This saved conversation belongs to another campaign.");
      // The source workspace and each admitted campaign have distinct store bindings.
      // Read the campaign first; retained browser metadata grants no authority.
      if (recoveryConversation && recoveryStore === result.store_id && result.conversations.some(item => item.id === recoveryConversation)) {
        const restored = await request<View>(path(campaign) + "?conversation=" + encodeURIComponent(recoveryConversation));
        if (restored.store_id !== result.store_id || restored.draft.campaign_id !== campaign)
          throw new Error("This saved conversation belongs to another campaign or store.");
        result = restored;
      }
      return result;
    })().then(result => {
      if (epoch.current === current) {setView(result); setCampaigns(result.campaigns);}
    }).catch(failure => {if (epoch.current === current) setError(failure instanceof Error ? failure.message : "Could not reopen the campaign.");});
    return () => {epoch.current++;};
  }, [campaign, conversationId, sourceStore, request, recoveryConversation, recoveryStore]);

  useEffect(() => {transcript.current?.scrollTo({top: transcript.current.scrollHeight});}, [view?.conversation?.latest_message, shortlists.length]);

  function choose(value: string) {
    epoch.current++; setView(undefined); setCampaign(value); setConversationId(""); setFreshConversation(null); setFreshNonce(null); setText(""); setInspect(false);
    history.replaceState(null, "", "/brief" + (value ? "?campaign=" + encodeURIComponent(value) : ""));
  }

  function toggleShortlist(artifactId: string, open: boolean) {
    setShortlistOpen(selected => open ? artifactId : selected === artifactId ? null : selected);
  }

  async function execute(command: Pending) {
    if (command.sourceStore !== sourceStore || command.body?.store_id !== (command.campaign ? view?.store_id : sourceStore)) {setError("This request belongs to another store. Recovery is blocked."); return;}
    if (command.campaign !== campaign) {setError("Reopen the original campaign before recovering this request."); return;}
    const current = epoch.current;
    setBusy(true); setError("");
    try {
      openrouter.assertSafe(command.body);
      session?.assertSafe(command.body);
      if (command.provider && (!session || command.campaign !== campaign)) throw new Error("Reopen the original campaign before recovering this model request.");
      let result = command.provider
        ? await session!.request<View>("/api/agent/run", command.body, true)
        : await request<View>(path(command.campaign) + (command.kind === "shortlist" ? "/shortlist" : ""), command.body);
      if (command.kind === "shortlist" && view?.conversation)
        result = await request<View>(path(command.campaign) + "?conversation=" + encodeURIComponent(view.conversation.id));
      if (epoch.current !== current) return;
      sessionStorage.removeItem(pendingKey); setPending(null); setText("");
      setView(result); setCampaigns(result.campaigns);
      if (command.kind === "shortlist") return; // Preserve the selected conversation and any fresh connection.
      setFreshConversation(null);
      setFreshNonce(null);
      if (result.conversation) setConversationId(result.conversation.id);
      if (!command.campaign) {
        setCampaign(result.draft.campaign_id);
      }
      history.replaceState(null, "", "/brief?campaign=" + encodeURIComponent(result.draft.campaign_id)
        + (result.conversation ? "&conversation=" + encodeURIComponent(result.conversation.id) : ""));
      if (/^(?:show|inspect) brief[.!?]*$/i.test(String(command.body.request))) setInspect(true);
    } catch (failure) {
      if (epoch.current === current) setError(failure instanceof Error ? failure.message : "The response was interrupted. Recover the original request.");
    } finally {if (epoch.current === current) setBusy(false);}
  }

  function submit() {
    if (!text.trim() || pending || busy || (campaign && !view)) return;
    try {
      openrouter.assertSafe(text);
      session?.assertSafe(text);
      if (/(?:sk-(?:or-v1-|proj-)?[a-z0-9_-]{16,}|bearer\s+[a-z0-9_.-]{20,})/i.test(text)) throw new Error("Remove credentials from the brief.");
    } catch (failure) {setText(""); setError(failure instanceof Error ? failure.message : "This text cannot be retained."); return;}
    try {
      if (campaign && /^(?:show|inspect)(?: me)?(?: the| saved)? shortlist[.!?]*$/i.test(text.trim())) {
        if (!shortlists.length) throw new Error("No shortlist is saved. Ask: Shortlist these sources, followed by video/channel links or handles.");
        setShortlistOpen(shortlists.at(-1)!.id); setText(""); setError(""); return;
      }
      const shortlist = Boolean(campaign && /^(?:please\s+)?(?:shortlist\b|find videos\b)/i.test(text.trim()));
      const provider = Boolean(campaign && view?.model === "provider" && !shortlist);
      const selected = session?.snapshot().selection;
      if (provider && (!selected || !session?.canUse(selected))) throw new Error("Connect this campaign's original account and choose a qualified model before sending.");
      const body = {request: text, operation_id: crypto.randomUUID().replaceAll("-", ""),
        store_id: view?.store_id ?? sourceStore,
        ...(!campaign && {model: preparation}),
        ...(campaign && {revision: view!.draft.revision, ...(!shortlist && {after_message: freshConversation ? 0 : view!.conversation?.latest_message ?? 0})}),
        ...(provider && {model: selected!.model, provider_selection_id: selected!.selection_id,
          ...((freshConversation || view?.conversation?.id) && {conversation_id: freshConversation ?? view!.conversation!.id}),
          ...(freshConversation && freshNonce && {conversation_nonce: freshNonce})})};
      const command: Pending = {sourceStore, campaign, body, provider, ...(shortlist && {kind: "shortlist"})};
      sessionStorage.setItem(pendingKey, JSON.stringify(command)); setPending(command); void execute(command);
    } catch (failure) {setError(failure instanceof Error ? failure.message : "Could not retain the original request. Your text is still here; free browser storage before sending.");}
  }

  return <section className="intake-page" aria-labelledby="brief-heading">
    <header className="brief-heading">
      <h1 id="brief-heading">{view?.draft.brief.title ?? "Prepare a campaign brief"}</h1>
      <p>{(view?.model === "provider" || view?.mode === "model_proposal") ? "Model interpretation · Proposed tasks retain their evidence. No product generation or delivery." : "Offline brief preparation · Your task wording is preserved. No model inference, generation or delivery."}</p>
      {!campaign && <details><summary>Preparation · {preparation === "simulated" ? "Keyless text baseline" : "Campaign-scoped model"}</summary>
        <label htmlFor={id+"-preparation"}>Brief preparation</label>
        <select id={id+"-preparation"} value={preparation} disabled={busy || Boolean(pending)} onChange={event => setPreparation(event.target.value)}>
          <option value="simulated">Keyless text baseline</option><option value="provider">Campaign-scoped model</option>
        </select><p>The model path first saves this campaign, then requires its own qualified account, model and budget.</p></details>}
      {view?.model === "provider" && session && <OpenRouterAccount key={campaign+sourceStore+(credentialConversation ?? "original")} session={session}
        ready={!busy} selectionBusy={busy || Boolean(view.conversation) && !freshConversation} defaultBudget="0"
        settingsDescription="Model and budget bind this conversation. Start a new conversation in the same campaign to qualify a fresh connection or model."
        onChange={() => setError("")} onModelSettings={() => setError("")}
        onModelSelect={() => setError("")} />}
      <label htmlFor={id+"-campaign"}>Saved campaign conversations (100 most recent)</label>
      <select id={id+"-campaign"} value={campaign} disabled={busy || Boolean(pending)} onChange={event => choose(event.target.value)}>
        <option value="">New campaign</option>
        {campaigns.map(item => <option key={item.campaign_id} value={item.campaign_id}>{item.title}</option>)}
      </select>
      {view?.model === "provider" && view.conversation && <button type="button" disabled={busy || Boolean(pending) || Boolean(freshConversation)} onClick={() => {
        const current = epoch.current;
        void newIntakeConversation(campaign).then(({id,nonce}) => {
          if (epoch.current === current) {setFreshConversation(id); setFreshNonce(nonce); setError("");}
        }).catch(() => {if (epoch.current === current) setError("Could not prepare a fresh conversation. Retry from this secure workspace.");});
      }}>New conversation for this campaign</button>}
      {view && (view.conversations.length > 1 || freshConversation) && <>
        <label htmlFor={id+"-conversation"}>Saved conversations in this campaign</label>
        <select id={id+"-conversation"} value={freshConversation ?? view.conversation?.id ?? ""} disabled={busy || Boolean(pending)} onChange={event => {
          setFreshConversation(null); setFreshNonce(null); setConversationId(event.target.value); setInspect(false);
          history.replaceState(null, "", "/brief?campaign="+encodeURIComponent(campaign)+"&conversation="+encodeURIComponent(event.target.value));
        }}>
          {freshConversation && <option value={freshConversation}>New conversation · qualify a connection</option>}
          {view.conversations.map(item => <option key={item.id} value={item.id}>{item.title} · {item.model}</option>)}
        </select>
      </>}
    </header>
    <div className="brief-transcript" ref={transcript}>
      {freshConversation && <p role="status">Your earlier history is preserved. Qualify a connection and model, then send a new request for this campaign.</p>}
      <CampaignChat conversation={view?.conversation ?? null} busy={busy} draftRevision={view?.draft.revision} onReviewDraft={() => setInspect(true)} />
      {shortlists.length > 0 && <VideoShortlist artifact={shortlists.at(-1)!} open={shortlistOpen === shortlists.at(-1)!.id}
        onToggle={value => toggleShortlist(shortlists.at(-1)!.id, value)} />}
      {!campaign && <><p>Paste the brief, even if it is rough. Reviewed workspace Knowledge will be linked to the request. Attachments and URL fetching are unavailable.</p>
        <button type="button" disabled={busy || Boolean(pending)} onClick={() => {setPreparation("simulated"); setText("Promote a voice tool: let viewers generate and play narration for an 8 second clip.");}}>Use keyless narration example</button></>}
      {view?.context_changed && <p role="status">Reviewed source material changed. Its dependent handoff is stale; revise the brief before preparing it again.</p>}
      {view && <details open={inspect} onToggle={event => setInspect(event.currentTarget.open)}>
        <summary id="draft-heading">Inspect campaign brief and drafts · revision {view.draft.revision}</summary>
        <p>Campaign {view.draft.campaign_id}. This is an internal working draft; package approval and export are unavailable.</p>
        <pre>{JSON.stringify(view.draft.brief, null, 2)}</pre>
        <ul>{view.draft.preparation_drafts.map(draft => <li key={draft.id}>{draft.title} · {draft.status}</li>)}</ul>
        {shortlists.slice(0,-1).map(artifact => <VideoShortlist key={artifact.id} artifact={artifact} open={shortlistOpen === artifact.id}
          onToggle={value => toggleShortlist(artifact.id, value)} />)}
        <button type="button" disabled={busy || Boolean(pending)} onClick={() => setText("Shortlist these sources: https://youtu.be/demoEdit001 @authored-editing https://youtube.com/watch?v=missing0001")}>Use keyless shortlist example</button>
        <p>Approved Knowledge, confirmed preferences, conversation and campaign artifacts remain separate. Correct or retire preferences in Knowledge. Retirement removes future context; it does not erase historical receipts or backups.</p>
      </details>}
      {!pending && !freshConversation && view?.run?.status === "running" && <button disabled={busy} onClick={() => void execute({sourceStore,campaign,provider:view.model === "provider",body:{run_id:view.run!.run_id,store_id:view.store_id}})}>Resume saved preparation</button>}
      {!pending && view?.initial_request && <button disabled={busy} onClick={() => {
        const provider = view.model === "provider";
        const selected = session?.snapshot().selection;
        if (provider && (!selected || !session?.canUse(selected))) {setError("Connect this campaign's account and choose a qualified model first."); return;}
        const command = {sourceStore,campaign,provider,body:{request:view.initial_request!.request,operation_id:view.initial_request!.run_id,
          revision:1,after_message:0,store_id:view.store_id,...(provider && {model:selected!.model,provider_selection_id:selected!.selection_id})}};
        try {sessionStorage.setItem(pendingKey, JSON.stringify(command)); setPending(command); void execute(command);}
        catch {setError("Could not retain the original request. Free browser storage before resuming.");}
      }}>Resume saved brief request</button>}
      {error && <p className="error" role="alert">{error}</p>}
      {pending && <div role="status"><p>{mismatch ? "This request belongs to another store. Recovery is blocked." : campaignMismatch ? "Reopen the original campaign before recovering this request." : "An original request is retained. Recover it before sending another message."}</p>
        <button disabled={busy || mismatch || campaignMismatch || Boolean(campaign && !view)} onClick={() => void execute(pending)}>Recover original brief request</button>
        <button disabled={busy} onClick={() => {sessionStorage.removeItem(pendingKey); setPending(null); setError("");}}>Discard retained request</button>
      </div>}
    </div>
    <form className="brief-composer agent-composer" onSubmit={event => {event.preventDefault(); submit();}}>
      <label htmlFor={id+"-message"}>{campaign ? "Refine this campaign" : "Campaign brief"}</label>
      <textarea id={id+"-message"} rows={2} maxLength={1500} value={text} disabled={busy || Boolean(pending)} required
        onChange={event => {try {openrouter.assertSafe(event.target.value); session?.assertSafe(event.target.value); setText(event.target.value);} catch {setText(""); setError("Keep provider keys in account controls.");}}}
        onKeyDown={event => {if (event.key === "Enter" && !event.shiftKey) {event.preventDefault(); if (!event.nativeEvent.isComposing && event.nativeEvent.keyCode !== 229) event.currentTarget.form?.requestSubmit();}}} />
      <button type="submit" disabled={busy || Boolean(pending) || !text.trim() || Boolean(campaign && !view)}>{busy ? "Saving…" : "Send brief message"}</button>
    </form>
  </section>;
}
