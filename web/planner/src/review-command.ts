/** A retained request is data, never permission to dispatch into another store. */
export const pendingReviewKey = "campaign-review:pending-v1";
export type ReviewAction = "save" | "approve" | "export" | "revoke";
export type PendingReview = {version: 1; action: ReviewAction; store: string; body: Record<string, unknown>};
export const paths: Record<ReviewAction, string> = {save: "/api/campaign/edit", approve: "/api/campaign/approve",
  export: "/api/campaign/export", revoke: "/api/campaign/revoke-approval"};
export function readPending(raw: string | null): PendingReview | null {
  if (raw === null) return null;
  const value = JSON.parse(raw);
  if (!value || value.version !== 1 || !Object.hasOwn(paths, value.action) || typeof value.store !== "string"
      || !/^[a-f0-9]{64}$/.test(value.store) || !value.body || value.body.store_id !== value.store
      || typeof value.body.operation_id !== "string" || !/^[a-f0-9]{32}$/.test(value.body.operation_id)
      || typeof value.body.campaign_id !== "string" || !Number.isSafeInteger(value.body.revision) || value.body.revision < 1) {
    throw new Error("The retained request cannot be verified. Discard it before starting another action.");
  }
  return value;
}
export function assertStore(pending: PendingReview, current: string, campaign: string) {
  if (pending.store !== current || pending.body.campaign_id !== campaign) {
    throw new Error("This retained request belongs to a different store or workspace. It was not sent.");
  }
}
export type EditablePlacement = {id: string; title: string; creative: string; source: string; catalog_ref?: string; source_reference?: string};
export type EditableDraft = {campaign_id: string; revision: number; brief: {title: string; goal: string;
  contexts: Record<string, {title: string; creative_ref: string}>}; placements: EditablePlacement[]};
export type EditValues = {title: string; goal: string; placements: EditablePlacement[]};
export function editValues(draft: EditableDraft): EditValues {
  return {title: draft.brief.title, goal: draft.brief.goal, placements: structuredClone(draft.placements)};
}
export function editIdentity(value: EditValues) {
  return JSON.stringify({title: value.title.trim(), goal: value.goal.trim(),
    placements: [...value.placements].sort((a,b) => a.creative.localeCompare(b.creative) || a.id.localeCompare(b.id))});
}
