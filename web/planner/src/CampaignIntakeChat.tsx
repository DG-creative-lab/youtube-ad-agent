import {useEffect, useId, useMemo, useRef, useState} from "react";
import {CampaignChat} from "./CampaignChat";
import type {Conversation} from "./CampaignChat";
import {openrouter} from "./openrouter-session";
import type {Selection} from "./openrouter-session";
import {OpenRouterAccount} from "./OpenRouterAccount";
import {intakeSession, newIntakeConversation} from "./intake-session";
import {VideoShortlist} from "./VideoShortlist";
import type {ShortlistArtifact} from "./VideoShortlist";
import {assertCredentialFreeText,hasSuppliedVideoSources,readRetainedIntakeCommand,serializeIntakeCommand} from "./intake-input";
import {SceneAssessment} from './SceneAssessment';
import {SceneAnalysisBatch} from './SceneAnalysisBatch';
import type {AnalysisBatch} from './SceneAnalysisBatch';
import type {SceneArtifact} from './SceneAssessment';

type Summary = {campaign_id: string; session_id: string; title: string; revision: number};
type MetadataCapability = {state: string; preferred: "authored_fixture" | "youtube_api"; authorization?: string; reason?: string;
  project_reference?: string; remaining_units?: number; max_units_24h?: number; max_requests?: number; expires_at?: number; search_enabled?: boolean; remaining_searches?: number};
type DiscoveryOptions = {query: string | null; country: string | null; language: string | null};
type AgentDiscoveryPlan = {id:string;kind:"discovery_plan";status:string;source:string;proposal:{query:string;context:string;reason:string;evidence:{source:string;quote:string}[]}};
type View = {analysis_batches?:AnalysisBatch[];agent_discovery?: {plan_id:string;shortlist_id:string;state:string};discovery_defaults?: {query: string; country: string | null; language: string | null}; initial_session_id: string; metadata_capability?: MetadataCapability; conversations: {id: string; title: string; model: string}[]; mode?: string; model?: string; context_changed?: boolean; draft: {campaign_id: string; revision: number; brief: {title: string; task: string; constraints: Record<string,unknown>}; preparation_drafts: {id: string; title: string; status: string}[]}; conversation: Conversation | null; campaigns: Summary[]; store_id: string; run?: {run_id: string; status: string} | null; initial_request?: {request: string; run_id: string} | null};
type Pending = {sourceStore: string; campaign: string; body: Record<string,unknown>; provider?: boolean; kind?: "shortlist" | "forget_metadata" | "scene" | "video"; preserveText?: boolean; download?:boolean};
const pendingKey = "campaign-intake:pending-v1";
const discoveryIntent = /^(?:(?:please|can you|could you|would you|help me)\s+)*(?:find|discover|search(?: for)?)\s+(?:(?:some|relevant|suitable|appropriate)\s+)*videos?\b/i;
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
  const [pending, setPending] = useState<Pending | null>(() => readRetainedIntakeCommand<Pending>(sessionStorage,pendingKey));
  const [inspect, setInspect] = useState(false);
  const [shortlistOpen, setShortlistOpen] = useState<string | null>(null);
  const [sceneOpen,setSceneOpen]=useState(()=>pending?.kind==='video'||pending?.kind==='scene');
  const [sceneCandidate,setSceneCandidate]=useState<{shortlist_id:string;video_id:string;authored:boolean}|null>(null);
  const [metadataSource, setMetadataSource] = useState<"authored_fixture" | "youtube_api" | null>(null);
  const [discoveryPlanning,setDiscoveryPlanning]=useState("agent");
  const [discoveryQuery,setDiscoveryQuery]=useState("");
  const [discoveryCountry,setDiscoveryCountry]=useState("");
  const [discoveryLanguage,setDiscoveryLanguage]=useState("");
  const selectedMetadataSource = metadataSource ?? view?.metadata_capability?.preferred ?? "authored_fixture";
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
      if (epoch.current === current) {
        setView(result); setCampaigns(result.campaigns);
        setMetadataSource(selected => selected ?? result.metadata_capability?.preferred ?? "authored_fixture");
      }
    }).catch(failure => {if (epoch.current === current) setError(failure instanceof Error ? failure.message : "Could not reopen the campaign.");});
    return () => {epoch.current++;};
  }, [campaign, conversationId, sourceStore, request, recoveryConversation, recoveryStore]);

  useEffect(() => {transcript.current?.scrollTo({top: transcript.current.scrollHeight});}, [view?.conversation?.latest_message, shortlists.length]);

  useEffect(() => {
    const live = shortlists.filter(artifact => artifact.result.source === "youtube_api" && artifact.availability === "available");
    if (!live.length) return;
    const expires = Math.min(...live.map(artifact => Math.min(artifact.result.metadata_expires_at ?? 0,view?.metadata_capability?.expires_at ?? Infinity)));
    const clearExpired = () => setView(current => {
      if (!current) return current;
      let changed = false;
      const artifacts = current.draft.preparation_drafts.map(value => {
        const artifact = value as ShortlistArtifact;
        const expiry = Math.min(artifact.result?.metadata_expires_at ?? Infinity,current.metadata_capability?.expires_at ?? Infinity);
        if (artifact.result?.source !== "youtube_api" || artifact.availability !== "available" || Date.now() < expiry*1000) return value;
        changed = true;
        return {...artifact,result:artifact.metadata_reference!,availability:"expired",metadata_freshness:"unavailable",metadata_reason:"metadata_expired"};
      });
      return changed ? {...current,draft:{...current.draft,preparation_drafts:artifacts}} : current;
    });
    const timer = window.setTimeout(clearExpired,Math.max(0,expires*1000-Date.now()));
    window.addEventListener("pageshow",clearExpired);
    window.addEventListener("focus",clearExpired);
    return () => {window.clearTimeout(timer);window.removeEventListener("pageshow",clearExpired);window.removeEventListener("focus",clearExpired);};
  }, [view]);

  function choose(value: string) {
    epoch.current++; setView(undefined); setCampaign(value); setConversationId(""); setFreshConversation(null); setFreshNonce(null); setText(""); setInspect(false);
    setMetadataSource(null); setShortlistOpen(null);
    setSceneOpen(false);setSceneCandidate(null);
    setDiscoveryPlanning("agent");setDiscoveryQuery("");setDiscoveryCountry("");setDiscoveryLanguage("");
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
      serializeIntakeCommand(command);
      if (command.provider && (!session || command.campaign !== campaign)) throw new Error("Reopen the original campaign before recovering this model request.");
      let result = command.provider
        ? await session!.request<View>("/api/agent/run", command.body, true)
        : await request<View>(path(command.campaign) + (command.kind === "shortlist" ? "/shortlist" : command.kind === "forget_metadata" ? "/shortlist/forget" : command.kind === "scene" ? "/scene" : ""), command.body);
      if (epoch.current !== current) return;
      if (command.kind === "forget_metadata" || command.kind === "scene" || command.kind === 'video') {
        // Acknowledged deletion cannot depend on a later history read succeeding.
        // Keep the selected conversation while replacing its metadata projection.
        const forgotten = result;
        setView(previous => previous ? {...previous,draft:forgotten.draft,campaigns:forgotten.campaigns,
          metadata_capability:forgotten.metadata_capability} : forgotten);
        setCampaigns(forgotten.campaigns);
        sessionStorage.removeItem(pendingKey); setPending(null); if (!command.preserveText) setText("");
        if(command.kind==='scene'&&command.download){
          const artifact=result.draft.preparation_drafts.find(x=>x.id===command.body.operation_id) as SceneArtifact|undefined;
          if(artifact?.handoff&&artifact.availability==='available'&&artifact.status==='current'){
            const url=URL.createObjectURL(new Blob([JSON.stringify(artifact.handoff,null,2)],{type:'application/json'}));
            const anchor=document.createElement('a');anchor.href=url;anchor.download='creative-scene-handoff.json';anchor.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
          } else setError('This handoff is stale or unavailable. Review current evidence before downloading.');
        }
        if (view?.conversation) {
          try {
            const refreshed = await request<View>(path(command.campaign) + "?conversation=" + encodeURIComponent(view.conversation.id));
            if (epoch.current === current) {setView(refreshed); setCampaigns(refreshed.campaigns);}
          } catch {
            if (epoch.current === current) setError(command.kind === 'scene' ? 'Scene command saved. Could not reload the selected conversation; reopen it to retry the read.' : "Live metadata was forgotten. Could not reload the selected conversation. Reopen it to retry the read.");
          }
        }
        return;
      }
      if (command.kind && view?.conversation)
        result = await request<View>(path(command.campaign) + "?conversation=" + encodeURIComponent(view.conversation.id));
      if (epoch.current !== current) return;
      sessionStorage.removeItem(pendingKey); setPending(null); if (!command.preserveText) setText("");
      setView(result); setCampaigns(result.campaigns);
      if(result.agent_discovery?.shortlist_id)setShortlistOpen(result.agent_discovery.shortlist_id);
      if (command.kind) return; // Preserve the selected conversation and any fresh connection.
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
      if (epoch.current === current) {
        setError(failure instanceof Error ? failure.message : "The response was interrupted. Recover the original request.");
        if(command.kind==='scene'||command.kind==='video'){
          // A denied refresh/download may reveal revoked source authority.
          // Hide cached private projections before attempting a fresh read.
          setView(previous=>previous?{...previous,draft:{...previous.draft,preparation_drafts:previous.draft.preparation_drafts.map(item=>{
            if(!('kind' in item)||!['scene_evidence','scene_inspection','scene_assessment','scene_review','creative_spec','creative_handoff'].includes(String(item.kind)))return item;
            const redacted={...item,status:'stale',availability:'unavailable'} as Record<string,unknown>;
            delete redacted.source;delete redacted.handoff;return redacted as typeof item;
          })}}:previous);
          try{
            const fresh=await request<View>(path(campaign)+(view?.conversation?'?conversation='+encodeURIComponent(view.conversation.id):''));
            if(epoch.current===current){setView(fresh);setCampaigns(fresh.campaigns);}
          }catch{/* The retained operation can still be recovered; revoked content stays hidden. */}
        }
      }
    } finally {if (epoch.current === current) setBusy(false);}
  }

  function retain(command: Pending) {
    openrouter.assertSafe(command.body);session?.assertSafe(command.body);
    sessionStorage.setItem(pendingKey,serializeIntakeCommand(command));
    setPending(command);void execute(command);
  }

  function sceneCommand(fields:Record<string,unknown>, download=false, preserveText=true) {
    if(!view||!campaign||pending||busy)return;
    try {
      const body={...fields,operation_id:crypto.randomUUID().replaceAll('-',''),store_id:view.store_id,revision:view.draft.revision};
      openrouter.assertSafe(body);session?.assertSafe(body);serializeIntakeCommand(body);
      const command:Pending={sourceStore,campaign,kind:'scene',preserveText,body,download};
      // Only a locator survives reload. Media and transcript remain transient.
      const locator={...command,body:{action:'recover',operation_id:body.operation_id,store_id:body.store_id,revision:body.revision}};
      sessionStorage.setItem(pendingKey,serializeIntakeCommand(locator));setPending(locator);
      setSceneOpen(true);void execute(command);
      return body.operation_id;
    } catch(failure){setError(failure instanceof Error?failure.message:'Could not prepare the scene command.');}
  }

  function sceneModel(evidenceId:string, preserveText=true, inspectionId?:string) {
    if(!view||!campaign||pending||busy)return;
    try {
      const selected=session?.snapshot().selection;
      if(!selected||!session?.canUse(selected))throw new Error('Reconnect this campaign and choose a qualified model before assessing the scene.');
      const body={request:'Assess this scene for verified opt-in product first use.',scene_id:evidenceId,
        ...(inspectionId&&{scene_inspection_id:inspectionId}),
        operation_id:crypto.randomUUID().replaceAll('-',''),revision:view.draft.revision,
        after_message:view.conversation?.latest_message??0,store_id:view.store_id,
        model:selected.model,provider_selection_id:selected.selection_id,
        ...((freshConversation||view.conversation?.id)&&{conversation_id:freshConversation??view.conversation!.id}),
        ...(freshConversation&&freshNonce&&{conversation_nonce:freshNonce})};
      retain({sourceStore,campaign,body,provider:true,preserveText});setSceneOpen(true);
    }catch(failure){setError(failure instanceof Error?failure.message:'Could not prepare model assessment.');}
  }

  async function youtubeScan(evidenceId:string){
    if(!view||!campaign||pending||busy||!session)return;
    const current=epoch.current;setBusy(true);let dispatched=false;
    try{
      if(session.snapshot().state!=='connected')throw new Error('Connect this campaign’s OpenRouter account before a Gemini video scan.');
      const model='google/gemini-3.7-flash';
      const catalogue=await session.models(model);
      const selected=await session.select(model,catalogue.catalogue_revision,'1.00','youtube_video');
      if(epoch.current!==current)return;
      const body={request:'Analyse this public YouTube video for the saved product task.',scene_id:evidenceId,
        operation_id:crypto.randomUUID().replaceAll('-',''),revision:view.draft.revision,after_message:0,
        store_id:view.store_id,model:selected.model,provider_selection_id:selected.selection_id};
      openrouter.assertSafe(body);session.assertSafe(body);
      const command:Pending={sourceStore,campaign,kind:'video',provider:true,preserveText:true,body};
      const locator:Pending={...command,body:{run_id:body.operation_id,store_id:body.store_id}};
      sessionStorage.setItem(pendingKey,serializeIntakeCommand(locator));setPending(locator);setSceneOpen(true);
      dispatched=true;void execute(command);
    }catch(failure){if(epoch.current===current)setError(failure instanceof Error?failure.message:'The Gemini video route is unavailable.');}
    finally{if(!dispatched&&epoch.current===current)setBusy(false);}
  }

  function metadataCommand(requestText: string, source: "authored_fixture" | "youtube_api", refresh: boolean, preserveText=false, discovery?: DiscoveryOptions) {
    if (!view || !campaign || pending || busy) return;
    try {
      openrouter.assertSafe(requestText); session?.assertSafe(requestText);
      const capability = view.metadata_capability;
      if (source === "youtube_api" && (capability?.state !== "available" || !capability.authorization))
        throw new Error("Live metadata is unavailable for this campaign. Choose the keyless example explicitly or ask its owner to renew the configured access.");
      if (discovery && source==="youtube_api" && !capability?.search_enabled)
        throw new Error("Brief-led search is not enabled in this campaign's metadata configuration. Supplied-link lookup remains available.");
      if (discovery) {openrouter.assertSafe(discovery);session?.assertSafe(discovery);}
      const command: Pending = {sourceStore,campaign,kind:"shortlist",preserveText,body:{request:requestText,
        operation_id:crypto.randomUUID().replaceAll("-",""),revision:view.draft.revision,store_id:view.store_id,
        ...(source === "youtube_api" && {source,metadata_authorization:capability!.authorization,refresh}),...(discovery && {discovery})}};
      retain(command);
    } catch (failure) {setError(failure instanceof Error ? failure.message : "Could not prepare the original metadata request.");}
  }

  function forgetMetadata(preserveText=false) {
    if (!view || !campaign || pending || busy) return;
    const command: Pending = {sourceStore,campaign,kind:"forget_metadata",preserveText,
      body:{operation_id:crypto.randomUUID().replaceAll("-",""),store_id:view.store_id}};
    try {retain(command);}
    catch {setError("Could not retain the original metadata deletion. Retry after freeing browser storage.");}
  }

  function discoveryField(value: string, setValue: (text: string) => void) {
    try {
      openrouter.assertSafe(value);session?.assertSafe(value);
      assertCredentialFreeText(value);
      setValue(value);
    } catch {setValue("");setError("Keep provider credentials in their private configuration.");}
  }

  function submit() {
    if (!text.trim() || pending || busy || (campaign && !view)) return;
    try {
      openrouter.assertSafe(text);
      session?.assertSafe(text);
      assertCredentialFreeText(text);
    } catch (failure) {setText(""); setError(failure instanceof Error ? failure.message : "This text cannot be retained."); return;}
    try {
      if(campaign&&/^(?:show|inspect) scenes?[.!?]*$/i.test(text.trim())){setSceneCandidate(null);setSceneOpen(true);setText('');setError('');return;}
      if(campaign&&/^assess (?:this )?scene[.!?]*$/i.test(text.trim())){
        const source=view?.draft.preparation_drafts.filter(x=>'kind' in x&&x.kind==='scene_evidence').at(-1);
        if(!source)throw new Error('Choose a shortlist candidate and attach permitted scene evidence first.');
        const inspected=view?.draft.preparation_drafts.filter(x=>'kind' in x&&x.kind==='scene_inspection'&&'evidence_id' in x&&x.evidence_id===source.id&&x.status==='current').at(-1);
        if(view?.model==='provider')sceneModel(source.id,false,inspected?.id);else sceneCommand({action:'assess',evidence_id:source.id},false,false);
        return;
      }
      if (campaign && /^forget(?: this campaign's)? live metadata[.!?]*$/i.test(text.trim())) {forgetMetadata();return;}
      if (campaign && /^refresh(?: the| this)? shortlist[.!?]*$/i.test(text.trim())) {
        const artifact = shortlists.at(-1);
        if (!artifact) throw new Error("No saved shortlist is available to refresh.");
        metadataCommand(artifact.request,artifact.result.source === "youtube_api" ? "youtube_api" : "authored_fixture",true,false,artifact.discovery_options);return;
      }
      if (campaign && /^(?:show|inspect)(?: me)?(?: the| saved)? shortlist[.!?]*$/i.test(text.trim())) {
        if (!shortlists.length) throw new Error("No shortlist is saved. Ask: Shortlist these sources, followed by video/channel links or handles.");
        setShortlistOpen(shortlists.at(-1)!.id); setText(""); setError(""); return;
      }
      const discover=Boolean(campaign && discoveryIntent.test(text.trim()) && !hasSuppliedVideoSources(text));
      const shortlist = Boolean(campaign && (/^(?:please\s+)?shortlist\b/i.test(text.trim()) || discoveryIntent.test(text.trim())));
      const agentDiscovery=discover && view?.model==="provider" && discoveryPlanning==="agent";
      if (shortlist && !agentDiscovery) {metadataCommand(text,selectedMetadataSource,false,false,discover ? {
        query:discoveryQuery.trim()||null,country:discoveryCountry.trim()||null,language:discoveryLanguage.trim()||null}:undefined);return;}
      const provider = Boolean(campaign && view?.model === "provider");
      const selected = session?.snapshot().selection;
      if (provider && (!selected || !session?.canUse(selected))) throw new Error("Connect this campaign's original account and choose a qualified model before sending.");
      if(agentDiscovery && selectedMetadataSource==='youtube_api' &&
        (view?.metadata_capability?.state!=='available'||!view.metadata_capability.search_enabled))
        throw new Error('Live search is unavailable for this campaign. Select the authored source explicitly or renew the configured search access.');
      const body = {request: text, operation_id: crypto.randomUUID().replaceAll("-", ""),
        store_id: view?.store_id ?? sourceStore,
        ...(agentDiscovery && {discovery:{contract:'agent-video-discovery/v1',source:selectedMetadataSource,
          metadata_authorization:selectedMetadataSource==='youtube_api'?view!.metadata_capability!.authorization:null,
          options:{query:discoveryQuery.trim()||null,country:discoveryCountry.trim()||null,language:discoveryLanguage.trim()||null}}}),
        ...(!campaign && {model: preparation}),
        ...(campaign && {revision: view!.draft.revision, after_message: freshConversation ? 0 : view!.conversation?.latest_message ?? 0}),
        ...(provider && {model: selected!.model, provider_selection_id: selected!.selection_id,
          ...((freshConversation || view?.conversation?.id) && {conversation_id: freshConversation ?? view!.conversation!.id}),
          ...(freshConversation && freshNonce && {conversation_nonce: freshNonce})})};
      const command: Pending = {sourceStore, campaign, body, provider};
      retain(command);
    } catch (failure) {setError(failure instanceof Error ? failure.message : "Could not retain the original request. Your text is still here; free browser storage before sending.");}
  }

  return <section className="intake-page" aria-labelledby="brief-heading">
    <header className="brief-heading">
      <h1 id="brief-heading" tabIndex={-1}>{view?.draft.brief.title ?? "Prepare a campaign brief"}</h1>
      <p>{(view?.model === "provider" || view?.mode === "model_proposal") ? "Model interpretation · Proposed tasks retain their evidence. No product generation or delivery." : "Offline brief preparation · Your task wording is preserved. No model inference, generation or delivery."}</p>
      {campaign && <p>Shortlists: {selectedMetadataSource === "youtube_api" ? (view?.metadata_capability?.state === "available" ? "live YouTube metadata · read only" : "live metadata unavailable") : "keyless authored example"}.</p>}
      {!campaign && <details><summary>Preparation · {preparation === "simulated" ? "Keyless text baseline" : "Campaign-scoped model"}</summary>
        <label htmlFor={id+"-preparation"}>Brief preparation</label>
        <select id={id+"-preparation"} value={preparation} disabled={busy || Boolean(pending)} onChange={event => setPreparation(event.target.value)}>
          <option value="simulated">Keyless text baseline</option><option value="provider">Campaign-scoped model</option>
        </select><p>The model path first saves this campaign, then requires its own qualified account, model and budget.</p></details>}
      {(view?.model === "provider" || sceneOpen || shortlists.length>0) && session && <OpenRouterAccount key={campaign+sourceStore+(credentialConversation ?? "original")} session={session}
        showModelPicker={view?.model==='provider'} connectionPurpose={view?.model!=='provider'?'Connect your OpenRouter account for Gemini public YouTube URL analysis. Your brief stays on its current preparation path.':undefined}
        ready={!busy} selectionBusy={busy || Boolean(view?.conversation) && !freshConversation} defaultBudget="0"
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
      {view?.draft.preparation_drafts.filter(a=>'kind' in a&&a.kind==='discovery_plan').slice(-1).map(item=>{
        const plan=item as unknown as AgentDiscoveryPlan;
        return <details key={plan.id} aria-label="Agent discovery plan"><summary>Agent discovery plan · {plan.status}</summary>
          <p>Proposed context: {plan.proposal.context}</p><p>Search query: {plan.proposal.query}</p><p>{plan.proposal.reason}</p>
          <p>Source: {plan.source==='youtube_api'?'YouTube API':'authored example'}. Search relevance is not verified scene fit.</p>
          {plan.proposal.evidence.map((e,index)=><blockquote key={index}>{e.quote}{" "}<cite>{e.source}</cite></blockquote>)}
        </details>;
      })}
      {shortlists.length > 0 && <VideoShortlist artifact={shortlists.at(-1)!} open={shortlistOpen === shortlists.at(-1)!.id}
        onToggle={value => toggleShortlist(shortlists.at(-1)!.id, value)} busy={busy || Boolean(pending)}
        onRefresh={() => metadataCommand(shortlists.at(-1)!.request,shortlists.at(-1)!.result.source === "youtube_api" ? "youtube_api" : "authored_fixture",true,true,shortlists.at(-1)!.discovery_options)}
        onForget={() => forgetMetadata(true)}
        onScene={videoId=>{setSceneCandidate({shortlist_id:shortlists.at(-1)!.id,video_id:videoId,authored:shortlists.at(-1)!.result.source==='authored_fixture'});setSceneOpen(true);}} />}
      {view&&(shortlists.length>0||Boolean(view.analysis_batches?.length))&&<SceneAnalysisBatch key={view.store_id+campaign} view={view}
        shortlistId={shortlists.at(-1)?.status==='current'?shortlists.at(-1)!.id:undefined} session={session??null} request={request} disabled={busy||Boolean(pending)}
        onChange={result=>{setView(previous=>previous&&previous.store_id===result.store_id&&previous.draft.campaign_id===result.draft.campaign_id&&previous.draft.revision<=result.draft.revision
          ? {...result,conversation:previous.conversation,run:previous.run}:previous);setCampaigns(result.campaigns);}}
        onReview={(shortlist,video)=>{setSceneCandidate({shortlist_id:shortlist,video_id:video,authored:false});setSceneOpen(true);}} />}
      {sceneOpen&&view&&<SceneAssessment key={sourceStore+campaign+conversationId+(freshConversation??'')+(sceneCandidate?.shortlist_id??'')+(sceneCandidate?.video_id??'')} campaign={campaign}
        artifacts={view.draft.preparation_drafts.filter(x=>'kind' in x&&['scene_evidence','scene_inspection','scene_assessment','scene_review','creative_spec','creative_handoff'].includes(String(x.kind))) as SceneArtifact[]}
        candidate={sceneCandidate} busy={busy||Boolean(pending)} model={view.model==='provider'} claims={'approved_claims' in view.draft.brief ? view.draft.brief.approved_claims as string[] : []} onCommand={sceneCommand} onModel={(id,inspection)=>sceneModel(id,true,inspection)} onYoutube={id=>void youtubeScan(id)} onError={setError} />}
      {!campaign && <><p>Paste the brief, even if it is rough. Reviewed workspace Knowledge will be linked to the request. Attachments and URL fetching are unavailable.</p>
        <button type="button" disabled={busy || Boolean(pending)} onClick={() => {setPreparation("simulated"); setText("Promote a voice tool: let viewers generate and play narration for an 8 second clip.");}}>Use keyless narration example</button></>}
      {view?.context_changed && <p role="status">Reviewed source material changed. Its dependent handoff is stale; revise the brief before preparing it again.</p>}
      {view && <details open={inspect} onToggle={event => setInspect(event.currentTarget.open)}>
        <summary id="draft-heading">Inspect campaign brief and drafts · revision {view.draft.revision}</summary>
        <p>Campaign {view.draft.campaign_id}. This is an internal working draft; package approval and export are unavailable.</p>
        <pre>{JSON.stringify(view.draft.brief, null, 2)}</pre>
        <ul>{view.draft.preparation_drafts.map(draft => <li key={draft.id}>{draft.title} · {draft.status}</li>)}</ul>
        {shortlists.slice(0,-1).map(artifact => <VideoShortlist key={artifact.id} artifact={artifact} open={shortlistOpen === artifact.id}
          onToggle={value => toggleShortlist(artifact.id, value)} busy={busy || Boolean(pending)}
          onRefresh={() => metadataCommand(artifact.request,artifact.result.source === "youtube_api" ? "youtube_api" : "authored_fixture",true,true,artifact.discovery_options)}
          onForget={() => forgetMetadata(true)}
          onScene={videoId=>{setSceneCandidate({shortlist_id:artifact.id,video_id:videoId,authored:artifact.result.source==='authored_fixture'});setSceneOpen(true);}} />)}
        <button type="button" onClick={()=>setSceneOpen(value=>!value)}>{sceneOpen?'Hide scene evidence':'Show scene evidence'}</button>
        <label htmlFor={id+"-metadata-source"}>Shortlist evidence source</label>
        <select id={id+"-metadata-source"} value={selectedMetadataSource} disabled={busy || Boolean(pending)}
          onChange={event => {setMetadataSource(event.target.value as "authored_fixture" | "youtube_api");setError("");}}>
          <option value="authored_fixture">Keyless authored example</option><option value="youtube_api">Live YouTube metadata · configured access required</option>
        </select>
        {view.metadata_capability && <p>Configured project: {view.metadata_capability.project_reference ?? "unavailable"}.
          {view.metadata_capability.remaining_units !== undefined && <> {view.metadata_capability.remaining_units} of {view.metadata_capability.max_units_24h} local read units remain in the rolling 24-hour allowance.</>}
          {view.metadata_capability.state !== "available" && <> Live metadata is unavailable: {view.metadata_capability.reason?.replaceAll("_"," ")}.</>}
          {view.metadata_capability.search_enabled ? <> Brief-led search is enabled; {view.metadata_capability.remaining_searches ?? "unknown"} locally reserved search requests remain in its separate rolling allowance.</> : <> This configuration permits supplied-source lookup only; brief-led live search requires v2 scope.</>}
          Credentials stay on the server; configuration is not proof of Google access.</p>}
        <button type="button" disabled={busy || Boolean(pending)} onClick={() => {setMetadataSource("authored_fixture");setText("Shortlist these sources: https://youtu.be/demoEdit001 @authored-editing https://youtube.com/watch?v=missing0001");}}>Use keyless shortlist example</button>
        <details><summary>Discovery settings · query, country and language</summary>
        {view.model==='provider'&&<><label htmlFor={id+'-discovery-planning'}>Search planning</label>
        <select id={id+'-discovery-planning'} value={discoveryPlanning} disabled={busy||Boolean(pending)} onChange={event=>setDiscoveryPlanning(event.target.value)}>
          <option value="agent">Agent query proposal</option><option value="baseline">Rules baseline</option></select>
        <p>The agent proposes one grounded query, then retrieves one bounded page through the selected source. No Gemini scan starts.</p></>}
        <label htmlFor={id+"-discovery-query"}>Discovery query override</label>
        <input id={id+"-discovery-query"} value={discoveryQuery} placeholder={view.discovery_defaults?.query ?? "Use saved product task"} maxLength={200} disabled={busy || Boolean(pending)} onChange={event=>discoveryField(event.target.value,setDiscoveryQuery)} />
        <label htmlFor={id+"-discovery-country"}>Discovery country override</label>
        <input id={id+"-discovery-country"} value={discoveryCountry} placeholder={view.discovery_defaults?.country ?? "Any country"} maxLength={30} disabled={busy || Boolean(pending)} onChange={event=>discoveryField(event.target.value,setDiscoveryCountry)} />
        <label htmlFor={id+"-discovery-language"}>Discovery language override</label>
        <input id={id+"-discovery-language"} value={discoveryLanguage} placeholder={view.discovery_defaults?.language ?? "Any language"} maxLength={30} disabled={busy || Boolean(pending)} onChange={event=>discoveryField(event.target.value,setDiscoveryLanguage)} />
        <p>Blank fields use the saved brief. Use country/language codes such as GB and en, or any. Country means availability; language is a relevance preference. No viewer location or intent is inferred.</p>
        <button type="button" disabled={busy || Boolean(pending)} onClick={()=>setText("Find videos for this brief.")}>Find videos from this brief</button>
        <p>Query wording starts from the saved task as an editable rules baseline; no additional model call is made. Search returns at most ten candidates in one page. Live search requires its own configured allowance.</p>
        </details>
        <p>Approved Knowledge, confirmed preferences, conversation and campaign artifacts remain separate. Correct or retire preferences in Knowledge. Retirement removes future context; it does not erase historical receipts or backups.</p>
      </details>}
      {!pending && !freshConversation && view?.run?.status === "running" && <button disabled={busy} onClick={() => void execute({sourceStore,campaign,provider:view.model === "provider",body:{run_id:view.run!.run_id,store_id:view.store_id}})}>Resume saved preparation</button>}
      {!pending && view?.initial_request && <button disabled={busy} onClick={() => {
        const provider = view.model === "provider";
        const selected = session?.snapshot().selection;
        if (provider && (!selected || !session?.canUse(selected))) {setError("Connect this campaign's account and choose a qualified model first."); return;}
        const command = {sourceStore,campaign,provider,body:{request:view.initial_request!.request,operation_id:view.initial_request!.run_id,
          revision:1,after_message:0,store_id:view.store_id,...(provider && {model:selected!.model,provider_selection_id:selected!.selection_id})}};
        try {retain(command);}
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
        onChange={event => {try {openrouter.assertSafe(event.target.value); session?.assertSafe(event.target.value); assertCredentialFreeText(event.target.value);setText(event.target.value);} catch {setText(""); setError("Keep provider keys in account controls.");}}}
        onKeyDown={event => {if (event.key === "Enter" && !event.shiftKey) {event.preventDefault(); if (!event.nativeEvent.isComposing && event.nativeEvent.keyCode !== 229) event.currentTarget.form?.requestSubmit();}}} />
      <button type="submit" disabled={busy || Boolean(pending) || !text.trim() || Boolean(campaign && !view)}>{busy ? "Saving…" : "Send brief message"}</button>
    </form>
  </section>;
}
