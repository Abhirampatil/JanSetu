# JanSetu security and deployment guide

This assessment uses two shared roles and synthetic data. Keep real citizen information out of the demo. The protections below address specific risks. A public deployment still depends on its hosting account, TLS proxy, browser and storage.

## 1. Create the accounts

From the repository root, run `python -m backend.configure` in the prepared Python environment. It asks twice for each password without echoing the input. Use a password manager and unique passphrases. It creates two salted Argon2id hashes and a random 32-byte JWT signing secret in a mode 0600 file. The hash settings are 32 MiB of memory, three passes and one lane.

At startup the server imports the hashes into `users.password_hash`. At sign-in the Argon2 library verifies the submitted password against that user's stored hash. A fresh database receives the configured hashes automatically. Repeated seeding preserves the accounts. Missing credentials, rejected hash settings or legacy demo configuration prevent startup.

The configuration and database contain sensitive information even though passwords are hashed. Keep both private. The setup file stays outside Git and the Docker build. Anyone with access to your Docker daemon, host account or hosting secrets can potentially read deployment credentials.

## 2. Follow a sign-in

The browser submits a password to the same origin. The API returns a signed JWT through Set-Cookie only. The cookie is HttpOnly and SameSite Strict, lasts 30 minutes and uses the Secure flag and a host-only __Host- name on HTTPS. Local HTTP uses a separate cookie name. The JWT includes a session ID, subject, timestamps, issuer and audience.

The API checks the signature, expiry, live server session and account role. Signing out revokes the server session and deletes the cookie. Changing the stored role invalidates the previous session on its next authenticated request. A restart signs everyone out. The JS client holds a separate CSRF token in memory. Authenticated changes require this token, a same-origin header check and JSON. The login endpoint also requires the configured origin and a custom request header.

HttpOnly prevents ordinary JavaScript from reading the JWT. Malicious code running in an active page could still issue requests or read form fields. The app restricts script loading to its own origin, uses React text escaping and disables third-party API documentation scripts. Keep dependencies updated and treat browser extensions as privileged software.

## 3. Protect case details and drafts

The SQL projection uses only the last four digits of each mobile field for lists, new cases, replays and updates. The history endpoint returns event metadata. The viewer receives no free-text notes. A secondary filter removes common phone-like sequences in returned notes. Free text can still reveal personal information in other forms.

For draft recovery the server gives the authenticated coordinator a random 256-bit draft key. React imports it as a non-exportable Web Crypto key in memory. Each save uses AES-GCM with a fresh 12-byte IV. Only the IV and encrypted content are written to localStorage. The server retains the key in the live session and can supply it again on refresh. A viewer never receives a key.

Saving a case, discarding a draft or signing out removes the stored draft. An expired session cannot recover it. A closed or suspended tab can leave ciphertext on disk until the app next runs. An old draft cannot be decrypted with a new login. A recent edit can be lost if you close the page before encryption finishes. When storage or Web Crypto is unavailable, the form stays in memory and shows a warning. Use one intake tab at a time.

**Storage limit.** Full names, mobile numbers and notes remain readable in SQLite and its backups. The browser also sends the original number in the submission body. Masking applies to returned data. Use HTTPS for all public traffic. Restrict database and backup access, encrypt storage, define retention and redaction policies, and replace shared roles with individual accounts before considering real records. Search terms can appear in proxy logs. Uvicorn access logging is disabled in the supplied launch commands.

## 4. Understand throttling

| Rolling window | Allowed per minute |
|---|---:|
| Login requests per direct network peer | 5 |
| Validly shaped login attempts per account across peers | 15 |
| General API requests per peer, including login | 120 |
| Logout requests per peer, separately budgeted | 30 |

The health probe is exempt. The server limits simultaneous password verification to two operations. A throttled response includes HTTP 429 and Retry-After in seconds. The app uses the direct socket peer. It ignores client-supplied forwarding headers under the supplied commands. Several visitors behind a shared proxy can count together and temporarily block each other. Enforce additional limits at the hosting edge when available.

This setup uses one worker. Restarting clears counters, active sessions and draft keys. Multiple workers would disagree about these values. Before scaling, move sessions and limits to a shared service, establish a trusted proxy policy and migrate write-heavy storage to a managed database.

## 5. Upgrade or deploy

1. Stop any older public service that still accepts passwordless sign-in. Keep a private backup of an existing database before changing it. SQLite startup adds the password hash column if missing. A fresh extraction uses a new local database unless you deliberately reuse the old one.
2. Remove legacy DEMO_MODE, COORDINATOR_PASSWORD, VIEWER_PASSWORD and CORS_ORIGINS from deployment settings. Rotate the signing secret and any previously used passwords. Keep separate credentials for local development and hosting.
3. In a private terminal at the repository root, run `.venv/bin/python -m backend.configure --render`. Choose two deployment passwords. The command prints three sensitive settings for use only in the hosting dashboard. It leaves your local file alone.
4. Deploy the repository with the supplied Render Blueprint or Docker web service. For COORDINATOR_HASH, VIEWER_HASH and JWT_SECRET, paste each value after the first equals sign, keeping all internal dollar signs and equals signs. Use the complete hash string. Never share the output, your screen during setup, the local configuration or your database.
5. Render supplies RENDER_EXTERNAL_URL. If using a custom domain, explicitly set APP_ORIGIN to the single public HTTPS origin, with no path. Point the health check to /api/health. Make sure the proxy preserves the public Host, redirects HTTP to HTTPS and prevents direct public access to the backend port. Keep a single worker and one instance.
6. In a private browser window verify the sign-in screen, then verify both accounts. In Developer Tools check that the session cookie has HttpOnly, Secure and SameSite Strict. A signed-out request to /api/grievances should return 401. Share the walkthrough publicly. Give a temporary viewer password privately only if needed. A coordinator can change all shared records.
7. Stop the local server before rotating credentials with `.venv/bin/python -m backend.configure --rotate`. This replaces the local file, including its signing secret and default origin. Restart the process or recreate the Compose service. For public rotation repeat steps 3–6 and restart all instances.
8. On every previous site address, browser profile and device used with the older build, clear that site's stored data after saving any work you still need. Opening the updated app removes its old v1 draft and old tab token on that origin. It cannot erase other origins, inactive tabs, backups or historical logs. If real data was previously exposed, assess what was collected, who could access it and what follow-up is appropriate.

## References

- [OWASP password storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)
- [OWASP session management](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)
- [OWASP cross-site request forgery prevention](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)
- [OWASP browser storage guidance](https://cheatsheetseries.owasp.org/cheatsheets/HTML5_Security_Cheat_Sheet.html)
- [Render environment variables](https://render.com/docs/environment-variables)
