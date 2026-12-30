# OWASP Top 10 (2021), mapped to ARCIP

Work the categories the scope touches.

- **A01 Access control:** every query for user data is scoped to the signed-in user; another user's resource is 404. Admin routes check the role. QStash endpoints reject unsigned calls.
- **A02 Cryptography:** secrets only from environment variables; none in git, logs or URLs. HTTPS only. JWT algorithm and secret come from settings.
- **A03 Injection:** parameterised queries only. Email templates escape fetched and user text. Fetched web text is data, never instructions to a model.
- **A04 Insecure design:** daily limits and duplicate prevention are enforced atomically. Jobs are safe to run twice. LLM and search spending is bounded (loop caps, retry caps).
- **A05 Misconfiguration:** no debug output or stack traces in responses; allowed hosts and CORS set from settings; no unauthenticated admin surface.
- **A06 Components:** requirements pinned; run a dependency audit if one is installed.
- **A07 Authentication:** refresh tokens rotate once, disabled users are refused, token lifetimes agree with session storage.
- **A08 Integrity:** model output is validated with Pydantic before use; migrations are append-only.
- **A09 Logging:** no tokens, email bodies or personal data in logs; failures carry a correlation ID.
- **A10 SSRF:** any server-side fetch of a user-supplied or discovered URL blocks private, loopback and link-local addresses, including after redirects.
