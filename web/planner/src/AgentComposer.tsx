import {useId, useRef, useState} from "react";
import {openrouter} from "./openrouter-session";
import type {Selection} from "./openrouter-session";
import type {MouseEventHandler} from "react";
import {AgentCapabilities, examples, useAgentCapabilities} from "./AgentCapabilities";

export type DraftPermission = "none" | "placements" | "instruction_test" | "knowledge";
export const draftPermissionLabels: Record<DraftPermission, string> = {
  none: "Review only", placements: "Placement draft", instruction_test: "Instruction-test draft", knowledge: "Knowledge proposal",
};

export function modelLabel(model: string) {
  if (model === "simulated") return "Offline demo";
  if (model === "simulated-inspect") return "Offline demo · inspect first";
  return model;
}

export type PlannerOptions = {
  models: {id: string; label: string; mode: string}[];
  default: string;
  catalogs: {id: string; label: string; count: number}[];
};
type Props = {
  preview: boolean;
  capabilityScope: string;
  providerSelection: Selection | null;
  providerConnected: boolean;
  providerAvailable: boolean;
  options: PlannerOptions;
  model: string;
  onModel: (model: string) => void;
  onSubmit: (request: string, catalog: string, draftPermission: DraftPermission) => Promise<boolean>;
  onCatalogs: (catalogs: PlannerOptions["catalogs"]) => void;
  catalogId: string;
  onCatalogId: (id: string) => void;
  busy: boolean;
  followup: boolean;
  starters?: {
    brief?: MouseEventHandler<HTMLAnchorElement>;
    results?: MouseEventHandler<HTMLAnchorElement>;
    offline: boolean;
    example?: string;
  };
  placementPrompt: boolean;
  text: string;
  onText: (text: string, placement?: boolean) => void;
  draftPermission: DraftPermission;
  onDraftPermission: (permission: DraftPermission) => void;
  request: <T>(path: string, body?: Record<string, unknown>) => Promise<T>;
};

export function AgentComposer({preview, options, model, onModel, onSubmit, onCatalogs, catalogId, onCatalogId, busy, followup, starters, placementPrompt, text, onText,
  draftPermission, onDraftPermission, request, capabilityScope, providerSelection, providerConnected, providerAvailable}: Props) {
  const [importing, setImporting] = useState(false);
  const [error, setError] = useState("");
  const [panel, setPanel] = useState<"model" | "catalog" | "import" | "permission" | "capabilities" | null>(null);
  const panelId = useId();
  const modelButton = useRef<HTMLButtonElement>(null);
  const messageInput = useRef<HTMLTextAreaElement>(null);
  const chosen = catalogId || options.catalogs[0]?.id || "";
  const remote = !["simulated", "simulated-inspect", ""].includes(model);
  const selectedModel = options.models.find(item => item.id === model) ?? (remote ? {id: model, label: model, mode: "openrouter"} : undefined);
  const modelChoices = preview ? options.models.filter(item => item.id === "simulated") : options.models;
  const displayModel = !model ? "Choose model" : remote ? selectedModel?.label ?? model : modelLabel(model);
  const providerReady = !remote || providerAvailable && providerConnected && providerSelection?.model === model;
  const selectedCatalog = options.catalogs.find(item => item.id === chosen);
  const disabled = busy || importing;
  const access = useAgentCapabilities(capabilityScope, request, !!starters || panel === "capabilities");
  const canImport = !preview || providerAvailable;
  const canPlace = starters?.offline && access.canRequestPlacements && !!selectedCatalog?.count;
  const canReview = starters?.results && access.canReview;
  const offlineExample = canPlace ? starters?.example : undefined;
  const needsChoice = placementPrompt && draftPermission !== "placements";
  const videoCount = (count: number) => count === 1 ? "1 video" : count + " videos";

  function setExample(message: string, placement = false) {
    setPanel(null);
    onText(message, placement);
    onDraftPermission("none");
    messageInput.current?.focus();
  }
  async function importCatalog(file?: File) {
    if (!file) return;
    setError("");
    setImporting(true);
    try {
      if (file.size > 700_000) throw new Error("Use a JSON catalog smaller than 700 KB.");
      const contents = await file.text();
      openrouter.assertSafe(contents);
      const rows: unknown = JSON.parse(contents);
      const result = await request<{id: string; catalogs: PlannerOptions["catalogs"]}>("/api/agent/catalog", {label: file.name.slice(0, 100), rows});
      onCatalogs(result.catalogs);
      onCatalogId(result.id);
      setPanel(null);
    } catch (failure) {
      setError(failure instanceof SyntaxError ? "Could not import the catalog. Use valid JSON with permitted video descriptions." : failure instanceof Error ? failure.message : "Could not import the catalog.");
    } finally {
      setImporting(false);
    }
  }
  return <form className="agent-composer" onKeyDown={event => {
    if (event.key === "Escape" && panel) {
      const trigger = event.currentTarget.querySelector<HTMLButtonElement>('button[aria-expanded="true"]');
      setPanel(null);
      trigger?.focus();
    }
  }} onBlur={event => {
    if (panel === "model" && !event.currentTarget.contains(event.relatedTarget)) setPanel(null);
  }} onSubmit={event => {
    event.preventDefault();
    if (needsChoice || !selectedCatalog?.count) return;
    void onSubmit(text, chosen, draftPermission).then(sent => {if (sent) {onText(""); onDraftPermission("none");}});
  }}>
    {starters && (starters.brief || canPlace || canReview) && <div className="task-starters" role="group" aria-label="Start a task">
      {canPlace && <button type="button" disabled={disabled || !!text} onClick={() => setExample(examples.classify_catalog, true)}>
        <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="10" r="6.5"/><path d="m15 15 6 6"/></svg>
        <span>Find placements<small>{placementPrompt ? "Request ready to edit" : text ? "Clear your message to start" : "Match the selected catalog"}</small></span>
      </button>}
      {starters.brief && <a href="/brief" onClick={starters.brief}>
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M13 4H5v16h14v-8M10 14l1-4 8-8 3 3-8 8z"/></svg>
        <span>Prepare a campaign<small>Open the working brief</small></span>
      </a>}
      {canReview && <a href="/campaign#results" onClick={starters.results}>
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4v16h16M9 15v-5m5 5V5m5 10v-3"/></svg>
        <span>Review results<small>Requires package approval</small></span>
      </a>}
    </div>}
    <div className="composer-input">
      <label className="sr-only" htmlFor={`${panelId}-message`}>{followup ? "Your message" : "Campaign request"}</label>
      <textarea ref={messageInput} aria-describedby={needsChoice ? panelId+"-example" : undefined} id={`${panelId}-message`} value={text} onChange={event => {try {openrouter.assertSafe(event.target.value); onText(event.target.value);} catch {event.target.value = ""; onText(""); setError("Keep the provider key only in the account field. This content was not saved.");}}} maxLength={1500} rows={3}
        placeholder={followup ? "Answer the agent or refine this campaign…" : "Ask a question or describe your task…"}
        disabled={disabled} required />
      {needsChoice && <div className="example-choice">
        <p id={panelId+"-example"}>Sending this request can save a placement draft for review. Nothing will be approved or launched.</p>
        <div>
          <button type="button" disabled={disabled} onClick={() => {setPanel(null); onDraftPermission("placements"); messageInput.current?.focus();}}>Allow placement draft</button>
          <button type="button" disabled={disabled} onClick={() => setExample("Summarise this campaign.")}>Use summary instead</button>
        </div>
      </div>}
      <div className="composer-toolbar">
        <div className="composer-actions">
          {providerAvailable ? <span className="composer-current-model">{model ? displayModel : "Set up OpenRouter in your account"}</span> : <button ref={modelButton} type="button" className="model-trigger" aria-label={`Model: ${displayModel}`}
            aria-expanded={panel === "model"} aria-controls={`${panelId}-models`} disabled={disabled}
            onClick={() => setPanel(panel === "model" ? null : "model")}>
            <span className="model-caption" aria-hidden="true">Model</span>
            <span className="model-value">{displayModel}</span><span aria-hidden="true">⌄</span>
          </button>}
          <button className="composer-send" aria-label={busy ? "Working" : followup ? "Send follow-up" : "Send request"}
            title={followup ? "Send follow-up" : "Send request"}
            disabled={disabled || needsChoice || !selectedCatalog?.count || !model || !text.trim() || !selectedModel || !providerReady}>
            <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
              <path d="M12 19V5m-6 6 6-6 6 6" />
            </svg>
          </button>
        </div>
      </div>
      {panel === "model" && <div id={`${panelId}-models`} className="model-menu" role="group" aria-label="Model options">
        <span className="label">Model</span>
        {modelChoices.map(item => <label key={item.id} className="model-option">
          <input type="radio" name={`${panelId}-model`} value={item.id} checked={item.id === model} disabled={disabled}
            onChange={() => {onModel(item.id); setPanel(null); modelButton.current?.focus();}} />
          <span><strong>{item.mode === "simulated" ? modelLabel(item.id) : item.label}</strong><small>{item.mode === "openrouter" ? "Live · enabled on this server" : "Offline · authored simulation"}</small></span>
        </label>)}
        <p>Changing the model starts a new conversation in this campaign.</p>
      </div>}
    </div>
    <div className="composer-pills" aria-label="Message options">
      <button type="button" className="composer-pill" disabled={disabled} aria-expanded={panel === "permission"}
        aria-controls={`${panelId}-permission`} onClick={() => setPanel(panel === "permission" ? null : "permission")}>
        Changes · {draftPermissionLabels[draftPermission]}
      </button>
      <button type="button" className="composer-pill" disabled={disabled} aria-expanded={panel === "catalog"}
        aria-controls={`${panelId}-catalog`} onClick={() => setPanel(panel === "catalog" ? null : "catalog")}>
        <svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="1.3" aria-hidden="true">
          <path d="m10 2 8 4-8 4-8-4 8-4Zm-8 8 8 4 8-4M2 14l8 4 8-4" />
        </svg> Catalog · {videoCount(selectedCatalog?.count ?? 0)}
      </button>
      {canImport && <button type="button" className="composer-pill" disabled={disabled} aria-expanded={panel === "import"}
        aria-controls={`${panelId}-import`} onClick={() => setPanel(panel === "import" ? null : "import")}>
        <span aria-hidden="true">+</span> Import
      </button>}
      <button type="button" className="composer-pill" aria-expanded={panel === "capabilities"}
        aria-controls={`${panelId}-capabilities`} onClick={() => setPanel(panel === "capabilities" ? null : "capabilities")}>
        Capabilities
      </button>
      <span className="catalog-caption" title={selectedCatalog?.label}>{selectedCatalog?.label}</span>
    </div>
    {panel === "capabilities" && <section id={`${panelId}-capabilities`} className="composer-panel" aria-label="Agent capabilities">
      <AgentCapabilities access={access} disabled={disabled || !!text}
        onExample={example => setExample(example, example === examples.classify_catalog)} />
    </section>}
    {panel === "permission" && <section id={`${panelId}-permission`} className="composer-panel" aria-label="Draft permissions">
      <label htmlFor={`${panelId}-draft-permission`}>Allowed draft changes</label>
        <select id={`${panelId}-draft-permission`} value={draftPermission} disabled={disabled}
          onChange={event => onDraftPermission(event.target.value as DraftPermission)}>
          {Object.entries(draftPermissionLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      <p>Review only keeps the campaign draft unchanged. Other choices allow one kind of change for this request. Approval, export and launch are separate actions.</p>
    </section>}
    {panel === "catalog" && <section id={`${panelId}-catalog`} className="composer-panel" aria-label="Catalog options">
      <label>Catalog
        <select value={chosen} onChange={event => onCatalogId(event.target.value)} disabled={disabled}>
          {options.catalogs.map(item => <option key={item.id} value={item.id}>{item.label} · {videoCount(item.count)}</option>)}
        </select>
      </label>
      {selectedCatalog && <p>{selectedCatalog.label} · {videoCount(selectedCatalog.count)} in this catalog. Changing catalogs keeps saved placements.</p>}
    </section>}
    {panel === "import" && <section id={`${panelId}-import`} className="composer-panel" aria-label="Import catalog">
      <label>Import JSON catalog<input type="file" accept="application/json,.json" disabled={disabled}
        onChange={event => {void importCatalog(event.target.files?.[0]); event.target.value = "";}} /></label>
      <p>Up to 200 permitted descriptions with video_id, description, source and source_reference. Use creator_supplied, licensed or synthetic sources.</p>
    </section>}
    {!selectedCatalog?.count && <p className="composer-note">{canImport
      ? "Import a JSON catalog of video descriptions to send a request."
      : "A catalog of videos is required to send a request. None is available here."}</p>}
    {offlineExample && !text && <div className="example-starter">
      <button type="button" className="example-action" disabled={disabled} onClick={() => setExample(offlineExample, true)}>
        Use the offline example <span aria-hidden="true">↗</span>
      </button>
      <p className="sample-note">Simulated model decisions using the selected catalog. No live YouTube search.</p>
    </div>}
    {providerAvailable && !model && <p className="composer-note">Choose your model and budget in OpenRouter account settings.</p>}
    {remote && !providerReady && <p className="revision" role="status">{providerAvailable ? "Open OpenRouter account settings to reconnect or choose a model for a new conversation." : "This saved model is unavailable here. Choose Offline demo to start a new conversation."}</p>}
    {followup && <p className="composer-note">A follow-up stops any unfinished request in this conversation.</p>}
    {importing && <p role="status">Importing catalog…</p>}
    {error && <p className="error" role="alert">{error}</p>}
  </form>;
}
