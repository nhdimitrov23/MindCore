# AGENTS.md — Dead Air (Liberhack)

## Project
Dead Air turns a verified specialist's free slot into a funded, confidential booking.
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
- `127.0.0.1:5432` forwards to PostgreSQL 18.7 in the Compose service `db`. The `postgres-data` volume keeps database state. The application uses `dead_air` as the dedicated non-superuser role `dead_air_app`.
- `backend/main.py` defines the Flask routes, `backend/templates/` holds Jinja pages, and `backend/static/` holds CSS. `backend/requirements.txt` pins Flask, Pydantic, and Psycopg.
- `compose.yaml` defines the database and bootstraps an empty volume. `backend/db.py` handles connections, migrations, and fictional seeding. Keep versioned SQL in `backend/migrations/`. `backend/test_api.py` checks the Flask routes, and `backend/test_database.py` exercises PostgreSQL in a temporary schema.
- Follow `docs/SPEC.md` for approved scope and `docs/HANDOFF.md` for current verification and next steps.

## Current workflows

- The homepage links to sign-in, registration, the specialist map, session types, and volunteering. Registration requires a self-reported 18+ confirmation and offers participant and specialist roles. Email ownership remains unverified.
- Specialists land on the Hours tab and edit their details and public office pin on the Profile tab. Pending specialists can edit their profiles. Admin approval is required before specialists can publish or appear in the participant directory.
- Participants can find and book a published slot, request another time from a specialist, or check other specialists at the same UTC start time. An offered slot uses the standard reservation flow. Booking chat is restricted to the participant and specialist on that booking.
- Specialists can see who booked and when and cancel upcoming slots. Cancellation keeps the booking record and restores any reserved sponsor funds in the same transaction. Sponsor dashboards show their own aggregate funding activity.
- Admins review specialist and volunteer applications, view upcoming appointments, create sponsor accounts, and record budget adjustments. Removing an account revokes access and keeps linked booking and funding records. See the README for creating the first administrator.

## Security baseline

- Keep app-wide CSRF enforcement in `backend/main.py`. Each state-changing form includes exactly one session token, verified before the route runs. Reject cross-origin browser submissions and keep the checks for anonymous forms, including signup and login.
- Validate request values with Pydantic and bind them as Psycopg parameters. Keep server-side role, account status, and object ownership checks. Use transactions and locks for reservations, cancellations, and fund changes. Prevent overlapping specialist slots and overlapping bookings for the same participant.
- Use the password-hashing helpers in `backend/db.py` and keep expiring server-side sessions and database-backed request limits in `backend/auth.py`. Migration `011_auth_limits.sql` adds the shared rate-limit table. Limits cover each network source and each email from that source. Duplicate and new registrations use the same public response.
- Keep the browser security headers, including the content security policy, frame denial, MIME sniffing protection, and no-store on HTML. Preserve the loopback host allowlist for development. Hosted mode uses an explicit HTTPS origin, a stable secret, HSTS, and Secure cookies. Both cookies use HttpOnly and SameSite Strict. Follow the README for hosted settings and enable proxy trust only for a single correctly configured reverse proxy.
- Verify authorization, CSRF, session handling, concurrency, and funding behavior with `python -m unittest discover -s backend -v`. Database tests use disposable schemas. Audit runtime dependencies before the final push.

## Database and demo environment
Use PostgreSQL in Docker for persistence from the first database milestone.
Compose reads `POSTGRES_PASSWORD` and `DEAD_AIR_APP_PASSWORD` from the local `.env`.
Dead Air reads `DATABASE_URL` from the project’s private `.env`. An exported value takes precedence. Apply pending database migrations before running the app.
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
