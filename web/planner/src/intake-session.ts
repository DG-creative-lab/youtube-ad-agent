import {OpenRouterSession} from "./openrouter-session";

/** Reuse the credential boundary, with independent campaign/store metadata. */
export function intakeSession(campaign: string, store: string, storage: Storage = sessionStorage, fetcher: typeof fetch = fetch.bind(globalThis)) {
  if (!/^campaign-[0-9a-f]{32}$/.test(campaign) || !store) throw new Error("Invalid working campaign context.");
  const base = "/api/campaign/intake/" + campaign;
  const scopedFetch: typeof fetch = (input, init) => {
    if (typeof input !== "string") return Promise.reject(new Error("Use a declared working-campaign route."));
    const target = input === "/api/agent/run" ? base + "/run"
      : /^\/api\/openrouter\/(connect|disconnect|models|select|reconcile)$/.test(input)
        ? base + input.replace("/api/", "/") : null;
    if (!target) return Promise.reject(new Error("This route is unavailable in working-brief preparation."));
    return fetcher(target, init);
  };
  const session = new OpenRouterSession(storage, scopedFetch, "campaign-brief-openrouter:" + store + ":" + campaign + ":");
  session.bindScope(JSON.stringify([store, campaign]));
  return session;
}
