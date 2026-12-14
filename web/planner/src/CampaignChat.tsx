import {AgentProgress, type Run} from "./AgentActivity";
import {KnowledgeContextView} from "./KnowledgeBase";
import type {KnowledgeContext} from "./KnowledgeBase";
import type {Selection} from "./openrouter-session";
import {useEffect, useRef} from "react";

type ReviewEvidence = {
  id: string; revision: number;
  sample_delivery: {label: string; source: string; coverage: string; rows: {
    creative_version: string; metrics: {impressions: number; clicks: number} | null;
  }[]};
  local_viewer_activity: {rows: {creative_version: string; arrivals: number; completions: number; unattributed_arrivals: number}[]};
  proposal: {title: string; correction?: {label: string; note: string}};
};

type ExperimentReview = {
  id: string;
  evidence: {
    revision: number;
    minimum_per_version: number;
    rows: {arm: "original" | "revised"; arrivals: number; completions: number}[];
    versions: {arm: "original" | "revised"; revision: number; content: {instruction: string}}[];
    correction: {label: string; note: string} | null;
  };
};

export type Conversation = {
  id: string;
  campaign_id: string;
  settings: {model: string; mode: string} & Partial<Selection>;
  latest_message: number;
  latest_run_id: string | null;
  messages: {
    id: number; role: "user" | "assistant"; content: string; run_id: string;
    revision: number; catalog_id: string; kind: string; created_at: string;
    knowledge_context?: KnowledgeContext;
    review?: ReviewEvidence; experiment_review?: ExperimentReview; review_needs_refresh?: boolean;
  }[];
};
export type ConversationSummary = {id: string; title: string; model: string};

function ExperimentEvidence({review, needsRefresh}: {review: ExperimentReview; needsRefresh?: boolean}) {
  const evidence = review.evidence;
  return <details className="chat-evidence">
    <summary>Experiment evidence · revision {evidence.revision}{needsRefresh ? " · Refresh needed" : ""}</summary>
    <h3>Recorded local activity by assigned version</h3>
    <ul>{evidence.versions.map(version => {
      const row = evidence.rows.find(item => item.arm === version.arm);
      const label = version.arm === "original" ? "Original" : "Revised";
      return <li key={version.arm}>
        <strong>{label} · revision {version.revision}</strong>
        {row && <> · {row.completions} of {row.arrivals} assigned visits completed</>}
        <p>{version.content.instruction}</p>
      </li>;
    })}</ul>
    <p>The draft decision uses an illustrative minimum of {evidence.minimum_per_version} assigned visits per version.</p>
    {evidence.correction && <p>Saved buyer correction: {evidence.correction.label}.
      {evidence.correction.note && <> Buyer note: “{evidence.correction.note}”</>}</p>}
    <p className="review-reference">Assessment {review.id}</p>
  </details>;
}

export function CampaignChat({conversation, busy, activeRun, loading, draftRevision, onReviewDraft}: {
  conversation: Conversation | null;
  busy: boolean;
  activeRun?: Run;
  loading?: string;
  draftRevision?: number;
  onReviewDraft?: () => void;
}) {
  const messages = useRef<HTMLOListElement>(null);
  const latest = conversation?.latest_message;
  useEffect(() => {
    if (messages.current) messages.current.scrollTop = messages.current.scrollHeight;
  }, [latest]);
  return <div className="campaign-chat" aria-label="Campaign conversation">
    {conversation?.messages.length ? <ol ref={messages} aria-label="Saved messages" tabIndex={0}>
      {conversation.messages.map(message => <li id={`message-${message.id}`} tabIndex={-1} key={message.id} className={`message message-${message.role}`}>
        <div className="message-heading">
          <strong>{message.role === "user" ? "You" : "Campaign agent"}</strong>
          <span>{message.role === "user" ? "From" : "At"} revision {message.revision}
            {message.kind === "needs_input" ? " · Question" : message.kind === "ready_for_review" ? " · Draft saved"
              : message.kind === "superseded" ? " · Superseded" : message.kind === "answered" ? (message.experiment_review ? " · Assessment saved" : " · Reply only")
                : message.kind === "needs_verification" ? " · Needs verification"
                  : message.kind === "waiting_for_evidence" ? " · Waiting for evidence" : ""}</span>
        </div>
        <p>{message.content}</p>
        {message.knowledge_context && <KnowledgeContextView context={message.knowledge_context} />}
        {message.kind === "ready_for_review" && message.revision === draftRevision &&
          <a href="#draft-heading" onClick={onReviewDraft}>Review draft revision {message.revision}</a>}
        {message.review && <details className="chat-evidence">
          <summary>Review evidence · revision {message.review.revision}{message.review_needs_refresh ? " · Refresh needed" : ""}</summary>
          <h3>Sample delivery · Fictional</h3>
          <p>{message.review.sample_delivery.label} · {message.review.sample_delivery.source} · {message.review.sample_delivery.coverage} coverage</p>
          <ul>{message.review.sample_delivery.rows.map(row => <li key={row.creative_version}>
            {row.creative_version}: {row.metrics ? `${row.metrics.impressions} impressions · ${row.metrics.clicks} clicks` : "Unknown · missing from sample report"}
          </li>)}</ul>
          <h3>Recorded local viewer activity</h3>
          <ul>{message.review.local_viewer_activity.rows.map(row => <li key={row.creative_version}>
            {row.creative_version}: {row.completions} of {row.arrivals} tagged visits completed
            {row.unattributed_arrivals > 0 && ` · ${row.unattributed_arrivals} unattributed visits excluded`}
          </li>)}</ul>
          <p>Viewer completions are counted separately from sample clicks. These observations do not establish causal lift.</p>
          {message.review.proposal.correction && <p>Saved buyer correction: {message.review.proposal.correction.label}.
            {message.review.proposal.correction.note && <> Buyer note: “{message.review.proposal.correction.note}”</>}</p>}
          <p className="review-reference">Review {message.review.id}</p>
        </details>}
        {message.experiment_review && <ExperimentEvidence review={message.experiment_review} needsRefresh={message.review_needs_refresh} />}
      </li>)}
    </ol> : !busy && <p className="revision">Start a conversation about this campaign. Your messages and the agent’s replies will be saved here.</p>}
    {busy && (loading ? <p className="revision" role="status">{loading}</p> : <AgentProgress run={activeRun} />)}
  </div>;
}
