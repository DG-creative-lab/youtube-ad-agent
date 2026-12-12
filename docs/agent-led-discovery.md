# Agent-led video discovery · #171

A saved campaign brief can now supply the context for finding publisher videos.
In a model campaign, ask **Find relevant videos for this brief**. The existing
qualified campaign model proposes a query, intended context and reason, citing
exact text from the request, saved brief or pinned reviewed Knowledge. The
application saves the proposal, then invokes the existing shortlist command.
Inspect **Agent discovery plan** and the sourced shortlist in the campaign chat.
No video URLs are required from the buyer.

```mermaid
flowchart LR
  B[Saved brief + reviewed Knowledge] --> P[Qualified model: proposed query + evidence]
  P --> S[Application: validate and save plan]
  S --> Q[Existing discovery: one search page]
  Q --> L[Inspect sourced shortlist]
  L -. Later explicit operation .-> G[Gemini scene analysis]
```

## Bounded first increment

The `agent-video-discovery/v1` contract allows one query, one search page and at
most ten results per original request. An operator's explicit query override is
binding; country/language options use the existing discovery constraints and
request directives. Country controls availability and language is a relevance
preference. Neither proves audience demographics or scene fit. Search result
ordering remains YouTube relevance, with no new model ranking or qualification.

The source is explicit: the default keyless authored example or an independently
configured YouTube API project with search enabled. A provider campaign needs its
existing OpenRouter connection and qualified text model selection to plan a
query. Planning uses the existing expiry, allowance and inference ledger. Live
metadata access has its separate project, campaign, source-use and rolling quota
controls. Admission rejects unavailable search access before planning; dispatch
checks the original metadata configuration again. Connection alone starts no work.
The optional **Rules baseline** retains deterministic brief-derived discovery;
supplied-link shortlisting and keyless campaigns retain their existing path.

## Tools and authority

`agent/discovery_skill.py` contains reviewed, versioned guidance on the existing
runner. This is a purpose-built capability on that runner, with no new agent
framework, skill loader, provider SDK or database schema. The scoped model gets
only `read_campaign`, `discover_videos` and `ask_brief_question`. The application
rejects undeclared tools even when returned by a model. `discover_videos` accepts
only query/context/reason and bounded exact evidence quotes. The application
chooses the campaign, actor, source, quota and operation identity; the model cannot
supply API credentials, project selection, additional searches or scan authority.
Evidence matching validates provenance, not the semantic quality of the proposal.

Planning receives our saved brief, pinned reviewed Knowledge and explicit query
options. API titles, descriptions, statistics and discovered video identifiers
are transient display data. They do not enter model prompts, immutable model
receipts, permanent campaign snapshots or browser recovery records. Existing
live metadata cache partitions, expiry, forget and restart behavior still apply.
Native history keeps our own search proposal and opaque API result references.

## Commit and recovery

1. The runner records the original scoped request and received model receipt.
2. The model tool validates current campaign revision and reviewed Knowledge,
   then atomically saves one discovery-plan artifact and terminal planning result.
3. After that write transaction closes, application continuation calls the
   existing shortlist command with a deterministic child operation, exact saved
   revision, store, source authorization and search options.
4. The existing command reserves quota, fetches outside the native write lock,
   validates the current input again and commits its original shortlist artifact.

The transcript says the **plan** was saved. Only a saved shortlist establishes
retrieval completion. A failure between the stages leaves a recoverable original
operation. Recovery reuses received model output and the child identity, without
new inference or another completed search. Original-command recovery resolves the
existing owned operation and validates its saved request and scope before applying
new-work admission. An exhausted search allowance cannot block receipt recovery
or acknowledgement of an already saved shortlist. Pending effects still require
current source authorization; fresh requests still require remaining quota.
Failed native tool writes roll back;
received receipts remain recoverable. Unknown upstream outcomes retain the
existing conservative receipt behavior. A changed brief, Knowledge set, store or
metadata grant blocks pending continuation. A completed operation cannot acquire
a different scope. Reads and reloads never launch search. Expired transient data
stays unavailable until an explicit permitted refresh.

## Evidence and remaining work

Native HTTP regressions exercise real temporary SQLite, authored model transport,
configured metadata adapters and recovery interleavings. Browser acceptance covers
brief → query → shortlist and interrupted-response recovery at desktop and phone
widths. These checks establish containment and workflow behavior; they do not
establish real search relevance or model quality. No live provider call is part
of this increment's verification.

[#172](https://github.com/DG-creative-lab/youtube-ad-agent/issues/172) will add bounded
multi-candidate orchestration into separately authorized Gemini URL analysis,
including aggregate spend and progress/recovery. It must carry source-use
permission and the existing ten-minute scan admission. This increment never scans,
approves, exports, generates a creative or launches an ad.
[#173](https://github.com/DG-creative-lab/youtube-ad-agent/issues/173) adds optional
campaign-video context while preserving brief-only discovery. Real provider
qualification and independent suitability evidence remain separate from offline
acceptance and human merge.
