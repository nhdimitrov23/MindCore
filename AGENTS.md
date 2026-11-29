# AGENTS.md — Mind Core

## Project
Mind Core helps adults find and book affordable appointments with specialists whose profiles an administrator has approved.
It is a coordination platform: no therapy, no chatbot, no diagnoses, no urgent-case triage.
Repository: https://github.com/nhdimitrov23/liberhack.git    Branch: main
Product copy: Bulgarian. Code, docs and commit messages: English.

## Technology stack

- Use Python and Flask for the application server and JSON routes. Render HTML with Jinja and style it with plain CSS.
- Validate inputs with Pydantic. Use Psycopg for PostgreSQL access, Docker Compose for the local database, and Python unittest for tests.
- Use CSS for routine animations and respect reduced-motion preferences. In M4, consider React only for an isolated browser animation component when the effect needs client-side state. Flask still serves the page.
- The current stack excludes Next.js, FastAPI, Tailwind CSS, a separate frontend server, and a Node.js application runtime. Keep any optional React build tooling scoped to the animation component.

## Architecture and local ports

- The project moved from a split Next.js frontend and FastAPI API to one Flask process. Flask renders the Bulgarian UI with Jinja and CSS and serves the JSON routes on the same origin. Python is the only server runtime.
- `127.0.0.1:8000` is the Flask development address. `GET /` serves the Bulgarian landing page and `GET /health` returns process health JSON. Both routes work before database setup.
- `127.0.0.1:5432` forwards to PostgreSQL 18.7 in the Compose service `db`. The `postgres-data` volume keeps database state. The application uses `mind_core` as the dedicated non-superuser role `mind_core_app`.
- `backend/main.py` configures Flask and registers the route blueprints. `backend/slots.py` handles availability and reservations, `backend/checkout.py` handles participant checkout, and `backend/funding.py` handles sponsor contributions. Jinja pages live in `backend/templates/`, and CSS and JavaScript live in `backend/static/`.
- `compose.yaml` defines the database and bootstraps an empty volume. `backend/db.py` handles connections, migrations, and fictional seeding. Keep versioned SQL in `backend/migrations/`. `backend/test_api.py` checks the Flask routes, and `backend/test_database.py` exercises PostgreSQL in a temporary schema.
- Use `docs/SPEC.md` for the original demo scope and `docs/HANDOFF.md` for environment setup and earlier verification. The workflows below describe the current calendar and checkout.

## Current workflows

- The Mind Core homepage highlights first-session vouchers, course discounts, pooled contributions and volunteering. The separate guide explains booking and eligibility. The service area is Burgas. The public catalogue and office map show approved local specialists, and signup and profile forms have no city selector. Legacy role labels display a profile number until a name is approved. Booking supports full-time specialists and independent practices. Only opted-in approved volunteers appear in the separate volunteer directory.
- The shared navigation uses the same links on each page for a given role. **Моят профил** is the rightmost link for participants and specialists.
- Signup saves the chosen name and keeps the site adults-only. Participants use the age checkbox. Specialists and volunteers confirm adulthood when submitting the form. Existing accounts with role labels can edit their display name. Email ownership remains unverified.
- Pending specialists can complete their profile and check review status. Approved specialists can publish hours in their approved formats, see bookings, cancel and respond to requests. Profile changes stay private until approved.
- Participants choose a UTC date, specialist and format. They can request another time or compare alternatives. Standard is €40 and reduced €20. A first-session voucher leaves a €1 commitment fee and unlocks donated inventory. Packages, credits and other discounted checkouts carry no extra fee. Chat stores messages and is limited to the two parties on a booking.
- Private support requests record the amount someone can afford for a first visit or a particular course. Admin approval issues an account-bound code backed by available simulated funds. Existing offers remain valid until their normal expiry. Cancellation restores booked support or package credit where applicable.
- Participants can share a therapy topic and a short description under a random request number. Only approved specialists can read new therapy requests or send offers. Participants can review profiles, accept or decline offers, and remove the description by closing the request. Legacy platform-navigation requests remain available to approved volunteers. Use fictional descriptions for testing and rehearsal.
- In local mode, successful simulated card donations go to one common fund, alongside existing sponsor balances. Keep anonymous donation checkouts scoped to the browser that started them. Admins view balances and funding activity, manage sponsor accounts and review partnership inquiries. Hosted contributions direct visitors to the partnership form until a real payment provider is integrated. Removing an account revokes access and keeps linked booking and funding records.

## Security baseline

- Keep app-wide CSRF enforcement in `backend/main.py`. Each state-changing form includes exactly one session token, verified before the route runs. Reject cross-origin browser submissions and keep the checks for anonymous forms, including signup and login.
- Validate request values with Pydantic and bind them as Psycopg parameters. Keep server-side role, account status, and object ownership checks. Use transactions and locks for reservations, cancellations, and fund changes. Prevent overlapping specialist slots and overlapping bookings for the same participant.
- Participant and sponsor payments are simulated. Keep demo card details in the browser. Calculate totals on the server and record simulated outcomes.
- Use the password-hashing helpers in `backend/db.py` and keep expiring server-side sessions and database-backed request limits in `backend/auth.py`. Migration `011_auth_limits.sql` adds the shared rate-limit table. Limits cover each network source and each email from that source. Duplicate and new registrations use the same public response.
- Keep the browser security headers, including the content security policy, frame denial, MIME sniffing protection, and no-store on HTML. Preserve the loopback host allowlist for development. Hosted mode uses an explicit HTTPS origin, a stable secret, HSTS, and Secure cookies. Both cookies use HttpOnly and SameSite Strict. Follow the README for hosted settings and enable proxy trust only for a single correctly configured reverse proxy.
- Verify authorization, CSRF, session handling, concurrency, and funding behavior with `python -m unittest discover -s backend -v`. Database tests use disposable schemas. Audit runtime dependencies before the final push.

## Database and demo environment
Use PostgreSQL in Docker for persistence from the first database milestone.
Compose reads `POSTGRES_PASSWORD` and `MIND_CORE_APP_PASSWORD` from the local `.env`.
Mind Core reads `DATABASE_URL` from the project’s private `.env`. An exported value takes precedence. Apply pending database migrations before running the app.
A fresh seed creates fictional accounts and the sponsor fund. For a same-day rehearsal, a demo administrator can issue a first-session voucher to the demo participant. Publish a future standard slot and apply the voucher at checkout.
Use Windows CMD on Windows and Bash or Fish on Arch Linux. The jury demo targets Arch Linux.
Before the demo, document and verify Arch Linux setup in README.md.
Cover runtime versions, Docker installation and PostgreSQL container startup, a dedicated local database and role,
environment variables, migrations, demo seeding, starting the Flask app, and the full booking smoke test.

## Jury rubric (check every milestone against it)
A. Technical mastery and security, 30%. All code is written during the event; work started earlier scores 0.
B. Radical critical thinking, 30%. A false claim is penalised.
C. Design and accessibility, 20%.
D. Presentation, 20%.
Bonus: a responsibly documented vulnerability in an existing system.

## Hard rules
1. No fabricated facts. Every statistic, partner, price or result shown in the UI or the pitch
   is listed in docs/CLAIMS.md with a source, or is labelled "simulated" or "proposed" on screen.
2. No real sensitive data anywhere. The demo uses seeded fake data only.
3. Follow the security baseline above for all routes and roles. Keep secrets out of the repo.
   The `.env.example` template may contain clearly fictional values.
4. Accessibility baseline: keyboard use, visible focus, contrast, alt text, reduced motion,
   loading, error and empty states.
5. Design follows docs/DESIGN.md. No generic AI layouts.
6. No dead buttons and no fake success messages.

## Approval policy
- Ask for approval at three points only: the five setup details, the scope lock at kickoff,
  and each milestone plan. The reply "go" is enough.
- Inside an approved milestone, decide routine things yourself.
  Stop and ask before changing scope or architecture.
- Ask only blocking questions, in one batch, each with a proposed default,
  so I can answer "defaults ok".
- Every milestone plan states an estimate in hours.
  If the work passes 1.5 times the estimate, stop and report.

## Git rules (shared branch main, one active coder)
Verify identity and state before any change:
  git rev-parse --show-toplevel
  git remote get-url origin
  git branch --show-current
  git status
Sync:
  git fetch origin
  git pull --ff-only origin main
Save:
  git status
  git add -A
  git diff --cached --name-only      (check for secrets and unrelated files)
  git commit -m "<true description>"
  git push origin main               (then confirm HEAD equals origin/main)
Checkpoint, after a verified and demo-safe push:
  git tag demo-ok-<N>
  git push origin demo-ok-<N>
Never force-push, never reset --hard, never discard local work, never commit .env files.
Never store an absolute local path in any project file.
Stop and ask if: the folder is not the expected repository, origin or branch differs,
the tree has unexpected changes, the pull cannot fast-forward, or authentication fails.
Do not push a broken or unfinished state to main without asking.

## Reply style
Plans in 12 lines or fewer, reports in 10 lines or fewer, unless I ask for detail.
Separate confirmed facts from recommendations.

## Documents (each has one job)
docs/BRIEF.md     challenge, rubric, concept
docs/SPEC.md      approved scope and architecture
docs/DESIGN.md    style system
docs/CLAIMS.md    sources ledger
docs/DECISIONS.md decisions and reasons
docs/HANDOFF.md   current status and the exact next task
docs/IDEAS.md     teammate proposals
