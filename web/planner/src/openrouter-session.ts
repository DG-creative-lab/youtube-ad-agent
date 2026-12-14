/** Raw keys are consumed once; current servers retain them behind scoped opaque handles. */
export type NativeBinding = {actor_id: string; client_id: string; brand_id: string; workspace_id: string; campaign_id: string};
function nativeTuple(binding: NativeBinding) {
  const values = [binding.actor_id, binding.client_id, binding.brand_id, binding.workspace_id, binding.campaign_id];
  if (values.some(value => typeof value !== "string" || !value)) throw new Error("Invalid native binding");
  return JSON.stringify(values);
}
export type Budget = "0" | "0.25" | "1.00";
export type Selection = {
  selection_id: string; connection_id: string; model: string; profile: "planner" | "structured_review" | "youtube_video";
  max_run_cost_usd: Budget; catalogue_revision: string; privacy?: unknown; routing?: unknown;
  charging_profile_version?: string; prices?: Record<string, string>;
};
export type ModelSort = "available" | "pricing-low-to-high" | "pricing-high-to-low" | "most-popular" | "intelligence-high-to-low";
export type ModelFilters = {max_input_price: string | null; max_output_price: string | null; sort: ModelSort};
export type Catalogue = {route_check_available?: boolean; catalogue_revision: string; observed_at: number; expires_at: number;
  models: {id: string; name: string; input_usd_per_million: string | null; output_usd_per_million: string | null;
    state: "candidate" | "eligible" | "blocked"; reason_codes: string[]}[]; next_cursor: string | null};
export type AccountSnapshot = {state: "disconnected" | "reconnect" | "connecting" | "connected" | "expired";
  connectionId: string | null; expiresAt: number | null; selection: Selection | null; epoch: number};
export class RequestError extends Error {
  constructor(message: string, readonly status: number, readonly code = "", readonly retryable = false) {super(message);}
}
export type RunAttempt = {kind: "offline" | "provider" | "unknown"; phase: "start" | "read" | "advance"; acknowledged: boolean};
/** A rejected unsaved offline start can be discarded; a saved or provider operation cannot. */
export function forgetFailedOfflineRun(error: unknown, attempt: RunAttempt) {
  return error instanceof RequestError && !error.code && attempt.kind === "offline" && !attempt.acknowledged
    && (attempt.phase === "start" && [400, 403, 404, 409].includes(error.status)
      || attempt.phase === "read" && error.status === 404);
}
export const id = () => crypto.randomUUID().replaceAll("-", "");
const prefix = "campaign-openrouter:";
const keyPaths = new Set(["/api/openrouter/connect", "/api/openrouter/models", "/api/openrouter/select",
  "/api/openrouter/status",
  "/api/openrouter/reconcile", "/api/agent/placements", "/api/agent/next-test", "/api/agent/instruction-review",
  "/api/agent/experiment-next-test", "/api/agent/run", "/api/agent/analysis"]);
const nullableReads = new Set([
  "/api/campaign/setup", "/api/campaign/instruction-test", "/api/campaign/instruction-finding",
]);
const messages: Record<string, string> = {
  authorization_expired: "This authorization expired, was cancelled or was already used. Connect again explicitly.",
  authorization_unavailable: "OpenRouter authorization could not complete. No automatic retry was made. Connect again explicitly.",
  provider_payment_required: "OpenRouter requires credits or an account billing change for this request.",
  provider_rate_limited: "OpenRouter or the selected provider rate-limited this request. Wait before starting a new request.",
  provider_privacy_unavailable: "OpenRouter found no endpoint matching the no-training data policy for this model.",
  provider_no_route: "OpenRouter found no available endpoint for the selected provider route.",
  provider_tools_rejected: "The provider rejected the required tool-calling settings despite its advertised capabilities.",
  provider_unavailable: "OpenRouter or the selected provider is temporarily unavailable.",
  provider_request_rejected: "OpenRouter rejected the request. Inspect the recorded HTTP status in Agent activity.",
  model_output_limit: "The model reached its output token limit before completing a tool call. Choose another model or start a new request with a supported larger limit.",
  model_tool_call_missing: "The model response did not contain the required tool call.",
  model_tool_call_multiple: "The model returned multiple tool calls; this agent accepts one call per step.",
  model_arguments_invalid: "The model returned invalid tool arguments.",
  model_refused: "The model declined this request.",
  model_input_limit: "The request cannot fit the model input limit. Shorten the message or choose a model with a larger context.",
  model_response_invalid: "The model response could not be used. No tool action was performed.",
  unsupported_capabilities: "This model does not support text input, text output and the required tools.",
  route_conditional_pricing: "The provider publishes conditional price tiers that this app cannot bound yet.",
  route_unknown_pricing: "The provider publishes an unrecognized billing unit that this app cannot bound.",
  route_reasoning_pricing: "The provider bills reasoning separately and this app cannot bound that charge yet.",
  unsupported_pricing: "Unknown or conditional charges prevent a bounded cost check. Choose another model.",
  route_tools_unsupported: "No provider route advertises both tool calling and tool choice.",
  route_required_choice_unsupported: "No compatible provider route supports required tool choice.",
  route_output_cap_unsupported: "No compatible provider route supports an output token limit.",
  route_context_unsupported: "The provider route has missing or insufficient context or token limits.",
  route_structured_unsupported: "No provider route supports the required structured output format.",
  route_unavailable: "OpenRouter reports no compatible provider endpoint for this model.",
  waiting_for_credentials: "Reconnect the original OpenRouter key, then resume this saved operation.",
  inference_outcome_unknown: "The provider outcome is unknown. This operation will not repeat the completion. Saved history remains available.",
  connection_expired: "This connection has expired. Start a new conversation with a new connection; the saved history remains available.",
  credential_mismatch: "This key does not match the original connection. Reconnect using the original key or replace the connection for new work.",
  selection_stale: "The selected route changed. Refresh the model catalogue and choose again for a new conversation.",
  route_unqualified: "This route is not qualified for this request. Choose an eligible model for a new conversation.",
  budget_exhausted: "The operation's budget or shared allowance is exhausted. Its original settings and history are retained.",
  admission_busy: "Another foreground request is busy. Wait, then explicitly resume the same operation.",
  catalogue_unavailable: "The model catalogue is unavailable. Retry the catalogue or use an offline model.",
  authority_unavailable: "Workspace access is temporarily unavailable. No automatic retry was made.",
  access_denied: "Workspace access was denied. Sign in with the appropriate campaign access.",
  sign_in_required: "Sign in again to use this workspace.",
  operation_conflict: "This operation has different saved inputs. Open its saved history before starting new work.",
  invalid_request: "This request was not accepted. Check the connection and selected settings.",
};

export function modelAvailabilityReason(code: string) {return messages[code] ?? "This model cannot be used with the current settings.";}

type ConnectionResult = {connection_id: string; expires_at: number; credential_transport?: string; credential_handle?: string};

export class OpenRouterSession {
  #cancelAuthorization: (() => void) | null = null;
  #key: string | null = null;
  #handle: string | null = null;
  #restoring: Promise<void> | null = null;
  #csrf = "";
  #hosted = false;
  #nativeScope: string | null = null;
  #keySession: Readonly<{csrf: string; scope: string}> | null = null;
  #identity: string | null = null;
  #scope: string | null = null;
  #timer: ReturnType<typeof setTimeout> | undefined;
  #listeners = new Set<() => void>();
  #query = 0;
  #selectionEpoch = 0;
  #snapshot: AccountSnapshot;
  readonly tabId: string;
  constructor(private storage: Storage, private fetcher: typeof fetch = fetch.bind(globalThis), private namespace = prefix) {
    this.tabId = storage.getItem(this.namespace + "tab_id") ?? id();
    storage.setItem(this.namespace + "tab_id", this.tabId);
    const connectionId = storage.getItem(this.namespace + "connection_id");
    this.#snapshot = {state: connectionId ? "reconnect" : "disconnected", connectionId, expiresAt: null, selection: null, epoch: 0};
  }
  snapshot = () => this.#snapshot;
  subscribe = (listener: () => void) => {this.#listeners.add(listener); return () => {this.#listeners.delete(listener);};};
  #publish(change: Partial<AccountSnapshot>) {this.#snapshot = {...this.#snapshot, ...change}; this.#listeners.forEach(listener => listener());}
  #invalidate(state: AccountSnapshot["state"], forget = false, keepHandle = false) {
    this.#cancelAuthorization?.();
    this.#key = null; this.#handle = null; this.#keySession = null;
    if (!keepHandle) this.storage.removeItem(this.namespace + "server_credential");
    clearTimeout(this.#timer);
    this.#query++; this.#selectionEpoch++;
    if (forget) this.storage.removeItem(this.namespace + "connection_id");
    this.#publish({state, epoch: this.#snapshot.epoch + 1, ...(forget && {connectionId: null, expiresAt: null, selection: null})});
  }
  clear = () => this.#invalidate(this.#snapshot.connectionId ? "reconnect" : "disconnected", false, true);
  logout = () => {this.#invalidate("disconnected", true); this.#identity = null; this.#scope = null; this.#nativeScope = null;};
  bindScope(scope: string, native: NativeBinding | null = null) {
    const nextNative = native ? nativeTuple(native) : null;
    if (this.#scope !== null && this.#scope !== scope || this.#nativeScope !== null && this.#nativeScope !== nextNative) this.logout();
    this.#scope = scope; this.#nativeScope = nextNative;
  }
  assertCurrent(epoch: number) {if (epoch !== this.#snapshot.epoch) throw new RequestError("The workspace or connection changed. Open the saved history before continuing.", 409, "client_context_changed");}
  #active() {
    if (this.#snapshot.expiresAt !== null && Date.now() >= this.#snapshot.expiresAt * 1000) this.#invalidate("expired");
    if ((!this.#key && !this.#handle) || this.#snapshot.state !== "connected") throw new RequestError(messages.waiting_for_credentials, 409, "waiting_for_credentials");
  }
  assertSafe(data: unknown) {
    const queue: [unknown, number, number][] = [[data, 0, 0]];
    let count = 0, characters = 0;
    while (queue.length) {
      const [value, depth, decodings] = queue.pop()!;
      if (++count > 100000 || depth > 64) throw new RequestError("The content exceeds the safe inspection limit.", 400, "invalid_request");
      if (typeof value === "string") {
        characters += value.length;
        if (characters > 8000000) throw new RequestError("The content exceeds the safe inspection limit.", 400, "invalid_request");
        if ((this.#key && value.includes(this.#key)) || (this.#handle && value.includes(this.#handle)) || /(?:sk-(?:or-v1-|proj-)?[a-z0-9_-]{16,}|bearer\s+[a-z0-9_.-]{20,}|AIza[a-z0-9_-]{35})/i.test(value)) throw new RequestError("Keep provider credentials only in the account field or transport. This content was not sent or saved.", 400, "credential_in_content");
        if (/^[\s]*[\[{"]/.test(value)) {
          let decoded: unknown;
          try {decoded = JSON.parse(value);} catch {continue;}
          if (decoded !== value) {
            if (decodings >= 8) throw new RequestError("The content exceeds the safe inspection limit.", 400, "invalid_request");
            queue.push([decoded, depth + 1, decodings + 1]);
          }
        }
      } else if (value && typeof value === "object") {
        if (!Array.isArray(value) && Object.getPrototypeOf(value) !== Object.prototype && Object.getPrototypeOf(value) !== null) throw new RequestError("Use plain command data.", 400, "invalid_request");
        for (const [key, item] of Object.entries(value)) queue.push([key, depth + 1, decodings], [item, depth + 1, decodings]);
      } else if (value !== null && value !== undefined && !["number", "boolean"].includes(typeof value)) throw new RequestError("Use plain command data.", 400, "invalid_request");
    }
  }
  serializeStart(start: {path: string; body: Record<string, unknown>}) {
    this.assertSafe(start.body);
    return JSON.stringify(start.body.provider_selection_id
      ? {provider: true, path: start.path, operation_id: start.body.operation_id ?? start.body.run_id,
         ...(start.body.run_id ? {run_id: start.body.run_id} : {})}
      : start);
  }
  #assertCredentialMetadata() {
    if (this.storage.getItem(this.namespace + "tab_id") !== this.tabId
      || this.storage.getItem(this.namespace + "connection_id") !== this.#snapshot.connectionId) {
      this.logout();
      throw new RequestError("This tab's connection metadata changed or was cleared. Reload the workspace before connecting again.", 409, "client_context_changed");
    }
  }
  async #verifyHostedSession(epoch: number) {
    if (!this.#hosted) return;
    const pinned = this.#keySession;
    try {
      if (!pinned || !this.#nativeScope || pinned.scope !== this.#nativeScope) throw new Error();
      // One fresh native read per command; never recurse through the credential transport.
      const response = await this.fetcher("/api/session", {method: "GET", cache: "no-store", credentials: "same-origin",
        headers: {"X-Local-Operator": this.storage.getItem("placement-review:operator") ?? "", "X-Placement-Review": "campaign"}});
      this.assertCurrent(epoch); this.#assertCredentialMetadata();
      if (response.status !== 200 || !response.headers.get("X-CSRF-Token") || response.headers.get("X-CSRF-Token") !== pinned.csrf) throw new Error();
      const binding = await response.json();
      this.assertCurrent(epoch); this.#assertCredentialMetadata(); this.assertSafe(binding);
      if (nativeTuple(binding) !== pinned.scope || this.#nativeScope !== pinned.scope || this.#keySession !== pinned) throw new Error();
    } catch {
      if (epoch !== this.#snapshot.epoch) this.assertCurrent(epoch);
      this.clear();
      throw new RequestError("Your staff session changed or could not be verified. Reload the workspace and sign in before connecting again. No credential request was sent.", 401, "staff_session_unverified");
    }
  }
  async request<T>(path: string, body?: Record<string, unknown>, credential = false): Promise<T> {
    if (path === "/api/session/end" && body) {
      // Check the known secret before clearing it, even when logout input itself is rejected.
      try {this.assertSafe(body);} finally {this.logout();}
    }
    const proof = this.storage.getItem("placement-review:operator") ?? "";
    if (this.#identity !== null && this.#identity !== proof) this.logout();
    this.#identity = proof;
    const epoch = this.#snapshot.epoch;
    const authorization = /^\/api\/openrouter\/(authorize|exchange|cancel)$/.test(path);
    if (credential && location.protocol !== "https:" && !["localhost", "127.0.0.1", "[::1]"].includes(location.hostname)) throw new RequestError("OpenRouter credentials require HTTPS outside the loopback demo.", 400, "invalid_request");
    if (credential && (!body || !keyPaths.has(path))) throw new RequestError("Credential transport is not allowed for this command.", 400, "invalid_request");
    if (credential) this.#assertCredentialMetadata();
    if (credential && !["/api/openrouter/connect","/api/openrouter/status"].includes(path)) this.#active();
    if (credential && path === "/api/openrouter/status" && !this.#handle) throw new RequestError(messages.waiting_for_credentials, 409, "waiting_for_credentials");
    this.assertSafe(body);
    if (credential) {
      if (this.#hosted) await this.#verifyHostedSession(epoch);
      this.assertCurrent(epoch); this.#assertCredentialMetadata();
      if (!["/api/openrouter/connect","/api/openrouter/status"].includes(path)) this.#active();
      this.assertSafe(body);
      if ((this.storage.getItem("placement-review:operator") ?? "") !== proof) {
        this.logout();
        throw new RequestError("The local operator changed. Reload the workspace before connecting again.", 409, "client_context_changed");
      }
    }
    const csrf = credential && this.#hosted ? this.#keySession!.csrf : this.#csrf;
    let response: Response;
    try {response = await this.fetcher(path, {method: body ? "POST" : "GET", cache: "no-store", credentials: "same-origin",
      headers: {"X-Local-Operator": proof, "X-Placement-Review": "campaign", ...(csrf && {"X-CSRF-Token": csrf}),
        ...(body && {"Content-Type": "application/json"}), ...(body && this.storage.getItem("campaign-planner:store") && {"X-Campaign-Store": this.storage.getItem("campaign-planner:store")!}),
        ...(credential && this.#handle && path !== "/api/openrouter/connect" ? {"X-OpenRouter-Handle":this.#handle} : credential && this.#key ? {"X-OpenRouter-Key": this.#key} : {})},
      body: body ? JSON.stringify(body) : undefined});}
    catch {throw new RequestError("The request outcome is unavailable. No automatic retry was made; open saved history before continuing.", 503, "request_outcome_unavailable");}
    if (authorization) this.assertCurrent(epoch);
    if (credential) {this.assertCurrent(epoch); this.#assertCredentialMetadata();}
    const responseCsrf = response.headers.get("X-CSRF-Token");
    if ((path === "/api/mode" || path === "/api/config") && responseCsrf) this.#hosted = true;
    this.#csrf = responseCsrf ?? this.#csrf;
    let result: any;
    try {
      result = await response.json();
      this.assertSafe(result);
      const nullable = response.ok && !body && nullableReads.has(path.split("?")[0]);
      if (typeof result !== "object" || (result === null && !nullable)) throw new Error();
    }
    catch {throw new RequestError("The response could not be read safely. No automatic retry was made; open saved history before continuing.", 503, "request_outcome_unavailable");}
    if (authorization) this.assertCurrent(epoch);
    if (credential) {this.assertCurrent(epoch); this.#assertCredentialMetadata();}
    if (!response.ok) {
      const code = typeof result.code === "string" ? result.code : "";
      if ([401, 403].includes(response.status) || ["credential_mismatch", "connection_expired", "sign_in_required", "access_denied", "waiting_for_credentials"].includes(code)) {
        this.#invalidate(code === "connection_expired" ? "expired" : this.#snapshot.connectionId ? "reconnect" : "disconnected");
      }
      throw new RequestError(messages[code] ?? ((credential || code || (path.startsWith("/api/openrouter/") || path.startsWith("/api/agent/"))) ? "The foreground request failed. No automatic retry was made." : result.error ?? "Request failed."), response.status, code, result.retryable === true);
    }
    return result;
  }
  // Read and empty the uncontrolled input before validation or the first await, including replacement failures.
  connect(input: HTMLInputElement, replace = false): Promise<void> {
    const consumed = input.value; input.value = "";
    const old = this.#snapshot.connectionId;
    this.#invalidate("connecting", replace);
    this.#key = consumed;
    const valid = this.#key !== null && /^[\x21-\x7e]{1,512}$/.test(this.#key);
    return this.#connectConsumed(valid, old, replace);
  }
  async #connectConsumed(valid: boolean, old: string | null, replace: boolean) {
    const epoch = this.#snapshot.epoch;
    try {
      if (!valid) throw new RequestError("Enter an ASCII OpenRouter key of at most 512 characters, without spaces or newlines.", 400, "invalid_request");
      if (this.#hosted) {
        if (!this.#csrf || !this.#nativeScope) throw new RequestError("Reload the workspace before connecting to OpenRouter.", 401, "staff_session_unverified");
        this.#keySession = Object.freeze({csrf: this.#csrf, scope: this.#nativeScope});
      }
      if (replace && old) {await this.request("/api/openrouter/disconnect", {connection_id: old, tab_id: this.tabId}); this.assertCurrent(epoch);}
      const result = await this.request<{connection_id: string; expires_at: number; credential_transport?:string; credential_handle?:string}>("/api/openrouter/connect",
        {operation_id: id(), tab_id: this.tabId, credential_transport:'handle-v1', ...(!replace && old && {resume_connection_id: old})}, true);
      this.assertCurrent(epoch);
      this.#installConnection(result);
    } catch (error) {
      if (epoch === this.#snapshot.epoch) this.#invalidate(old && !replace ? "reconnect" : "disconnected");
      throw error instanceof RequestError ? error : new RequestError("Could not connect OpenRouter. The key was cleared; enter it again to retry.", 503);
    }
  }
  #installConnection(result: ConnectionResult) {
    if (!/^[a-f0-9]{64}$/.test(result.connection_id) || !Number.isFinite(result.expires_at) || result.expires_at * 1000 <= Date.now()) throw new RequestError("The connection response is unavailable. Enter the key again to retry.", 503);
    if (result.credential_transport === 'handle-v1' && !/^[a-f0-9]{64}$/.test(result.credential_handle??'')) throw new RequestError('The server connection handle is unavailable. Reconnect explicitly.',503);
    this.storage.setItem(this.namespace + "connection_id", result.connection_id);
    if (result.credential_transport === 'handle-v1') {
      if (!/^[a-f0-9]{64}$/.test(result.credential_handle??'')) throw new RequestError('The server connection handle is unavailable. Reconnect explicitly.',503);
      this.#handle=result.credential_handle!;this.#key=null;
      this.storage.setItem(this.namespace+'server_credential',JSON.stringify({handle:this.#handle,connectionId:result.connection_id,
        expiresAt:result.expires_at,scope:this.#scope,native:this.#nativeScope,csrf:this.#keySession?.csrf??null}));
    }
    this.#publish({state: "connected", connectionId: result.connection_id, expiresAt: result.expires_at});
    this.#timer = setTimeout(() => this.#invalidate("expired"), Math.max(0, result.expires_at * 1000 - Date.now()));
  }
  cancelAuthorization = () => {
    // The account dialog also exposes cancellation during existing-key connect/restore.
    if (this.#snapshot.state === 'connecting' || this.#cancelAuthorization) this.#invalidate(this.#snapshot.connectionId ? 'reconnect' : 'disconnected');
  };
  connectWithOpenRouter(): Promise<void> {
    const previous = this.#snapshot.connectionId;
    const popup = window.open('about:blank', '_blank', 'popup,width=620,height=760');
    if (!popup) {
      return Promise.reject(new RequestError('Allow the OpenRouter connection window to open, then connect again.', 400));
    }
    this.#invalidate('connecting', true);
    const epoch = this.#snapshot.epoch;
    if (this.#hosted && this.#csrf && this.#nativeScope) this.#keySession = Object.freeze({csrf:this.#csrf,scope:this.#nativeScope});
    return new Promise<void>((resolve, reject) => {
      let state: string | null = null, finished = false, exchanging = false;
      const cleanup = () => {clearInterval(timer); window.removeEventListener('message', returned); popup.close(); this.#cancelAuthorization = null;};
      const cancel = () => {
        if (finished) return;
        finished = true; cleanup();
        if (state) void this.request('/api/openrouter/cancel', {state,tab_id:this.tabId}).catch(() => {});
        reject(new RequestError('OpenRouter connection cancelled. No model request was made.', 409));
      };
      const fail = (error: unknown) => {
        if (finished) return;
        finished = true; cleanup();
        if (state) void this.request('/api/openrouter/cancel', {state,tab_id:this.tabId}).catch(() => {});
        if (epoch === this.#snapshot.epoch) this.#invalidate('disconnected',true);
        reject(error instanceof RequestError ? error : new RequestError('OpenRouter connection could not complete. Connect again explicitly.',503));
      };
      const returned = (event: MessageEvent) => {
        if (event.origin !== location.origin || event.source !== popup || event.data?.type !== 'campaign-openrouter-authorization' || exchanging || finished) return;
        if (event.data.failed) {fail(new RequestError('OpenRouter authorization was not completed. Connect again when ready.',409)); return;}
        if (!state || event.data.state !== state || typeof event.data.code !== 'string' || !/^[A-Za-z0-9_-]{1,1024}$/.test(event.data.code)) return;
        exchanging = true;
        void (async () => {
          this.assertCurrent(epoch); this.#assertCredentialMetadata();
          if (this.#hosted) await this.#verifyHostedSession(epoch);
          const result = await this.request<ConnectionResult>('/api/openrouter/exchange', {state,code:event.data.code,tab_id:this.tabId});
          this.assertCurrent(epoch); this.#assertCredentialMetadata();
          if (finished) return;
          if (result.credential_transport !== 'handle-v1') throw new RequestError('The server connection handle is unavailable.',503);
          this.#installConnection(result);
          finished = true; cleanup(); resolve();
        })().catch(fail);
      };
      const deadline = Date.now()+300000;
      const timer = setInterval(() => {
        if (Date.now() >= deadline || !exchanging && popup.closed) this.cancelAuthorization();
      },500);
      this.#cancelAuthorization = cancel;
      window.addEventListener('message', returned);
      void (async () => {
        if (previous) await this.request('/api/openrouter/disconnect',{connection_id:previous,tab_id:this.tabId});
        this.assertCurrent(epoch);
        if (this.#hosted) await this.#verifyHostedSession(epoch);
        const result = await this.request<{state:string;expires_at:number;authorization_url:string}>('/api/openrouter/authorize',{operation_id:id(),tab_id:this.tabId});
        // A cancelled pending begin may still return: retire only its original state.
        if (finished || epoch !== this.#snapshot.epoch) {
          if (/^[a-f0-9]{64}$/.test(result.state)) void this.request('/api/openrouter/cancel',{state:result.state,tab_id:this.tabId}).catch(()=>{});
          return;
        }
        const target = new URL(result.authorization_url);
        if (!/^[a-f0-9]{64}$/.test(result.state) || !Number.isFinite(result.expires_at) || result.expires_at*1000<=Date.now()
          || target.origin !== 'https://openrouter.ai' || target.pathname !== '/auth' || target.searchParams.get('state') !== result.state
          || target.searchParams.get('callback_url') !== location.origin+'/openrouter/callback'
          || target.searchParams.get('code_challenge_method') !== 'S256' || !/^[A-Za-z0-9_-]{43}$/.test(target.searchParams.get('code_challenge')??'')) throw new RequestError('Invalid OpenRouter authorization response.',503);
        state = result.state;
        popup.location.replace(target.href);
      })().catch(fail);
    });
  }
  hasServerConnection=()=>this.storage.getItem(this.namespace+'server_credential')!==null;
  restore():Promise<void> {
    if(this.#restoring)return this.#restoring;
    if(this.#snapshot.state==='connected'||this.#snapshot.state==='connecting')return Promise.resolve();
    let saved:any;
    try{saved=JSON.parse(this.storage.getItem(this.namespace+'server_credential')??'null');}catch{return Promise.resolve();}
    if(!saved)return Promise.resolve();
    if(!/^[a-f0-9]{64}$/.test(saved.handle??'')||saved.connectionId!==this.#snapshot.connectionId||!Number.isFinite(saved.expiresAt)
      ||saved.expiresAt*1000<=Date.now()||saved.scope!==this.#scope||saved.native!==this.#nativeScope
      ||this.#hosted&&saved.csrf!==this.#csrf){
      this.#invalidate(saved.expiresAt*1000<=Date.now()?'expired':'reconnect');return Promise.resolve();
    }
    const epoch=this.#snapshot.epoch;this.#handle=saved.handle;
    if(this.#hosted&&this.#csrf&&this.#nativeScope)this.#keySession=Object.freeze({csrf:this.#csrf,scope:this.#nativeScope});
    this.#publish({state:'connecting'});
    this.#restoring=(async()=>{
      try{
        const result=await this.request<{connection_id:string;expires_at:number;selection:Selection|null}>('/api/openrouter/status',
          {connection_id:saved.connectionId,tab_id:this.tabId},true);
        this.assertCurrent(epoch);
        if(result.connection_id!==saved.connectionId||!Number.isFinite(result.expires_at)||result.expires_at*1000<=Date.now()
          ||result.expires_at>saved.expiresAt)throw new RequestError('The original server connection changed. Reconnect explicitly.',409);
        this.#publish({state:'connected',expiresAt:result.expires_at,selection:result.selection});
        this.#timer=setTimeout(()=>this.#invalidate('expired'),Math.max(0,result.expires_at*1000-Date.now()));
      }catch(failure){
        if(epoch===this.#snapshot.epoch)this.#invalidate('reconnect',false,failure instanceof RequestError&&failure.status>=500);
        throw failure;
      }finally{this.#restoring=null;}
    })();
    return this.#restoring;
  }
  async disconnect() {
    const connection = this.#snapshot.connectionId;
    this.#invalidate("disconnected", true);
    if (connection) await this.request("/api/openrouter/disconnect", {connection_id: connection, tab_id: this.tabId});
  }
  async models(search: string, cursor: string | null = null, filters?: ModelFilters) {
    const query = ++this.#query; const epoch = this.#snapshot.epoch;
    const result = await this.request<Catalogue>("/api/openrouter/models", {connection_id: this.#snapshot.connectionId,
      tab_id: this.tabId, search: search.slice(0, 100), cursor, ...(filters && {...filters, tools_only: true})}, true);
    this.assertCurrent(epoch);
    if (query !== this.#query) throw new RequestError("A newer catalogue request replaced this result.", 409, "client_context_changed");
    if (result.route_check_available !== undefined && typeof result.route_check_available !== "boolean"
      || !Array.isArray(result.models) || result.models.length > 20 || typeof result.catalogue_revision !== "string" || !Number.isFinite(result.observed_at) || !Number.isFinite(result.expires_at)
      || result.models.some(row => !row || typeof row.id !== "string" || typeof row.name !== "string" || !["candidate", "eligible", "blocked"].includes(row.state) || !Array.isArray(row.reason_codes) || row.reason_codes.some(code => typeof code !== "string"))) {
      throw new RequestError("The model catalogue response is unavailable. Refresh the catalogue or use an offline model.", 503, "catalogue_unavailable");
    }
    return result;
  }
  resetSelection() {this.#selectionEpoch++; this.#publish({selection: null});}
  async select(model: string, catalogue: string, budget: Budget, profile: Selection["profile"] = "planner") {
    const operation = ++this.#selectionEpoch; const epoch = this.#snapshot.epoch;
    const result = await this.request<Selection>("/api/openrouter/select", {operation_id: id(), connection_id: this.#snapshot.connectionId,
      tab_id: this.tabId, model_id: model, catalogue_revision: catalogue, profile, max_run_cost_usd: budget}, true);
    this.assertCurrent(epoch);
    if (operation !== this.#selectionEpoch) throw new RequestError("Model settings changed before selection completed.", 409, "client_context_changed");
    if (result.model !== model || result.profile !== profile || result.max_run_cost_usd !== budget || result.connection_id !== this.#snapshot.connectionId) {
      throw new RequestError("The selected settings do not match this request.", 409, "selection_stale");
    }
    if (profile === "planner") {this.storage.setItem(this.namespace + "display_model", model); this.#publish({selection: result});}
    return result;
  }
  hydrate(settings?: Partial<Selection>) {
    if (settings?.selection_id && settings.connection_id && settings.model && settings.profile && settings.max_run_cost_usd && settings.catalogue_revision) {
      this.#selectionEpoch++; this.#publish({selection: settings as Selection});
    }
  }
  async structured(model: string) {
    const chosen = this.#snapshot.selection;
    this.#active();
    if (!chosen || chosen.model !== model || chosen.connection_id !== this.#snapshot.connectionId) throw new RequestError(messages.waiting_for_credentials, 409, "waiting_for_credentials");
    const catalogue = await this.models(model);
    return this.select(model, catalogue.catalogue_revision, chosen.max_run_cost_usd, "structured_review");
  }
  canUse(settings?: Partial<Selection>) {
    return this.#snapshot.state === "connected" && !!(this.#key||this.#handle) && !!settings?.connection_id && settings.connection_id === this.#snapshot.connectionId;
  }
}
export const openrouter = new OpenRouterSession(sessionStorage);
export const request = <T>(path: string, body?: Record<string, unknown>, credential = false) => openrouter.request<T>(path, body, credential);
window.addEventListener("pagehide", openrouter.clear);
window.addEventListener("pageshow", event => {if (event.persisted) openrouter.clear();});
