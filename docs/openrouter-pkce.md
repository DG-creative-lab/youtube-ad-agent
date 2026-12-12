# Connect with OpenRouter

The account dialog now defaults to **Connect with OpenRouter**. A popup sends the
operator to OpenRouter for account authorization and returns to the existing
campaign. No key copy/paste is required. The optional **Use an existing key** path
is retained for original-connection recovery and compatibility.

This adapts the PKCE pattern from the sibling commerce project, without importing
its login stack. It connects the provider account; it does not sign the operator
into this application's workspace or grant model execution authority.

## Command and credential lifecycle

1. `authorize` uses current operator/session, workspace, installation, campaign,
   tab and native store identity. The server generates an independent random
   verifier and state, retains them only in bounded process memory for at most
   five minutes, and returns an S256 challenge and an exact configured callback.
   Duplicate pending operations retain their original identity and deadline.
2. OpenRouter's authorization form is prefilled with a US$1 provider credit limit
   and one-hour key expiration. These are suggestions the user may change there;
   the app does not assume they enforce its own budgets. No inference starts.
3. `/openrouter/callback` is an inert public page, requiring no application cookie.
   It removes the query before doing other work, has no remote assets or fetches,
   and relays the bounded code/state only to its same-origin opener. The initiating
   page accepts only its exact popup, origin and pending state. The callback does
   not receive a provider key or grant application access.
4. `exchange` requires the original authenticated application proof/CSRF and fresh
   scope/store validation. Only one exchange may claim a state. The adapter posts
   code/verifier/S256 to the fixed OpenRouter endpoint, with bounded response/time,
   no redirect and no retry. The existing provider connect command validates the
   returned key, persists its salted verifier, and stores the raw key in the
   existing temporary credential store. The browser receives the existing scoped
   opaque handle. Native histories, logs and browser recovery contain no raw key,
   OAuth code or PKCE verifier.
5. Pending authorization expires or is invalidated by cancellation, another
   connection attempt, original-key connection, disconnect, sign-out, session
   context change, server restart or store replacement. Authority/store and phase
   are checked again before accepting the exchange and installing the lease.
   Cancelling a completed-but-unacknowledged exchange revokes its local lease.
   Errors and lost responses do not repeat the exchange automatically.

Cancel connection and closing the account dialog also invalidate pending manual-key
connections. Their late responses cannot install or persist a credential handle;
original reconnect locators remain available where applicable.

The connection keeps its existing fixed maximum one-hour/session deadline; the
five-minute authorization window does not shorten the new connection to five
minutes or extend an existing connection. Reload uses the existing handle/status
check. No persistent credential vault, background refresh or shared service key is
introduced. Preview requests share bounded in-memory authorization state across
request-local services; cold instances lose that state and require explicit
reconnection. The callback works without a Strict invite cookie on the cross-site
return, but the exchange still requires the authenticated original page.

A new authorization issues a new key/connection. It cannot resume a saved model
operation pinned to another key. Its receipt/history remain available; use the
original-key recovery path where still eligible, or start explicitly new work.
Disconnect forgets/revokes local access; the user manages the issued key in
OpenRouter. Already dispatched inference retains its existing accounting.

## Preserved spend and authority boundary

Model/endpoint qualification, privacy policy, immutable selections, explicit run
budgets, aggregate reservation/settlement and original-operation recovery remain
on the existing application path. Authorization writes no model selection, agent
run, inference reservation, creative revision or approval. It neither scans a URL
nor retries any previous paid request. Offline mode remains the default.

## Ownership and verification

`ports/provider_authorization.py` defines the exchange and attempt-state contracts.
`application/provider_authorization.py` owns callback and authorization-URL policy;
`provider_sessions.py` owns current authority, native connection commit, lease
installation and revocation. Memory/transport mechanics live in the adapters;
bootstrap wires them for configured OpenRouter metadata. Local, hosted and invited
preview routes use the same commands. `OpenRouterSession` owns the popup epoch and
uses the existing handle/reload path; `OpenRouterAccount` owns the dialog.

Authored HTTP and browser tests cover acceptance, no inference, original scope,
callback replay, expiry/restart, cancellation/late results, key recovery and
reload/disconnect. These checks do not claim a real OpenRouter sign-in, actual
provider-issued key expiration, hosted deployment or model-quality verification.
Production access/proxy logs must exclude OAuth callback query strings; local
request logging is disabled. No live connection or inference is part of this build.

[OpenRouter PKCE documentation](https://openrouter.ai/docs/guides/overview/auth/oauth).
