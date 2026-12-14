import {OpenRouterSession} from "./openrouter-session";

/** A scoped name, not permission. The server still checks owner and qualification. */
export async function newIntakeConversation(campaign: string) {
  if (!/^campaign-[0-9a-f]{32}$/.test(campaign)) throw new Error("Choose a saved working campaign.");
  const nonce = crypto.randomUUID().replaceAll("-", "");
  const encoded = new TextEncoder().encode(JSON.stringify("working-brief-conversation/v1:"+campaign+":"+nonce));
  const digest = await crypto.subtle.digest("SHA-256", encoded);
  const id = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2,"0")).join("").slice(0,32);
  return {id, nonce};
}

/** Reuse the credential boundary, with independent campaign/store metadata. */
export function intakeSession(campaign: string, store: string, conversation?: string, storage: Storage = sessionStorage, fetcher: typeof fetch = fetch.bind(globalThis)) {
  if (!/^campaign-[0-9a-f]{32}$/.test(campaign) || !store || conversation !== undefined && !/^[0-9a-f]{32}$/.test(conversation)) throw new Error("Invalid working campaign context.");
  const base = "/api/campaign/intake/" + campaign;
  const scopedFetch: typeof fetch = (input, init) => {
    if (typeof input !== "string") return Promise.reject(new Error("Use a declared working-campaign route."));
    const target = input === "/api/agent/run" ? base + "/run"
      : input === "/api/agent/analysis" ? base + "/analysis"
      : /^\/api\/openrouter\/(authorize|exchange|cancel|connect|disconnect|models|select|status|reconcile)$/.test(input)
        ? base + input.replace("/api/", "/") : null;
    if (!target) return Promise.reject(new Error("This route is unavailable in working-brief preparation."));
    return fetcher(target, init);
  };
  const session = new OpenRouterSession(storage, scopedFetch, "campaign-brief-openrouter:" + store + ":" + campaign + ":" + (conversation ? conversation + ":" : ""));
  session.bindScope(JSON.stringify([store, campaign, conversation ?? "original"]));
  return session;
}
