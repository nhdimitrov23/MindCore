## Where we are

Computer #1 is handing off the Dead Air foundation and approved scope. Windows database installation was paused during setup. The receiving computer runs Arch Linux and will complete M1, the PostgreSQL database foundation. The repository contains a Docker Compose service and setup instructions. The application currently serves the Bulgarian health-check page and a FastAPI `/health` endpoint.

## Works and verified

- Foundation push and `demo-ok-1` were verified against GitHub. The checked-out `main`, cached `origin/main`, and local tag all pointed to the foundation SHA during this review.
- On Computer #1, `npm --prefix frontend run build` passed, `npm --prefix frontend audit` reported zero vulnerabilities, and `pip check` reported no broken requirements. The operator confirmed the browser showed **Връзката с API работи.**
- The handoff review compared the application sources, requirements, and frontend lockfile to the Git index. They match the published foundation, and the existing production build still contains the home page. The handoff changes are documentation and Docker configuration.

## Broken or unfinished

- PostgreSQL installation and container startup on Computer #1 were paused. Runtime validation belongs to the Arch Linux laptop. Use the Docker steps below and provision a fresh local volume there.
- Application database connection, migrations, and fictional seed data are the work of M1. The current `/health` endpoint checks FastAPI only.
- Seeded account sign-in, authorization, scheduling, booking, and sponsor funding remain unimplemented. Use the health page as the current runnable checkpoint.

## Exact next task

**M1 — Database foundation, estimated 3 hours.** Verify the receiving checkout and Docker Engine, start the pinned PostgreSQL 18.7 container, and create the local database and a non-superuser application role. Verify the database before starting app changes. Use `compose.yaml`, `.env.example`, and the database sections of `README.md` for setup.

- Add versioned SQL under `backend/migrations/`, a documented connection and migration entry point, and an idempotent fictional seed. Update `backend/requirements.txt` if the connection needs a PostgreSQL driver. Add the real configuration variable names to `.env.example` with blank values.
- Model accounts and role values, slots, bookings, and sponsor funding rows needed by the approved flow. Use database constraints for valid roles, one reservation per slot, and nonnegative amounts stored in integer cents. M2 adds sign-in and publishing. M3 adds the sponsored booking transaction and dashboard.
- Acceptance requires a healthy container, a host application connection through `127.0.0.1:5432` as `dead_air_app` to `dead_air`, applied migrations, a second migration and seed run that creates no duplicates, and a constraint test that rejects a duplicate slot reservation. Record the exact commands used and keep the existing `/health` check working.
- Main risks are a Docker service or port conflict, using the admin role in the app, and accidental reuse of credentials. Check the engine before starting, use the dedicated role, and keep local secrets out of Git.

## Decisions made since the last handoff

- Use the official `postgres:18.7` image on both platforms, with a named volume and port `5432` published to loopback. Run the frontend and API on the host.
- Pause Windows setup and resume on Arch Linux. Recreate the local database and passwords on that laptop.
- Limit M1 to the database. Move sign-in, server-side role checks, and the slot workflow to M2. Keep the funding workflow in M3. See `docs/DECISIONS.md`.

## Environment

Use the receiving computer's own GitHub account and an authorized repository URL. Foundation versions on Computer #1 were Node.js 24.18.0, npm 12.2.3, Python 3.14.5, Next.js 16.4.6, FastAPI 0.162.5, and Uvicorn 0.54.0. Install and record the actual runtime versions on Arch. Use the repo lockfile and Python requirements for application packages. [Arch Docker package](https://archlinux.org/packages/extra/x86_64/docker/) · [Arch Docker Compose package](https://archlinux.org/packages/extra/x86_64/docker-compose/) · [Arch Python virtual environments](https://wiki.archlinux.org/title/Python/Virtual_environment)

Install the host tools first. For an existing clone, skip cloning and run the verification from its root. Stop on a repo or branch mismatch, unexpected changes, or mismatched Git SHAs.

```bash
sudo pacman -Syu --needed git nodejs npm python python-pip curl docker docker-compose
sudo systemctl enable --now docker.service
sudo docker version
sudo docker compose version
git clone --branch main https://github.com/nhdimitrov23/liberhack.git
cd liberhack
git rev-parse --show-toplevel
git remote get-url origin
git branch --show-current
git status --short --branch
git fetch origin
git pull --ff-only origin main
git rev-parse HEAD
git rev-parse origin/main
node --version
npm --version
python --version
```

From the repository root, create the local environment file if needed.

```bash
test -f .env || cp .env.example .env
```

Set `POSTGRES_PASSWORD` privately in `.env`, then validate and start the container.

```bash
sudo docker compose config --quiet
sudo docker compose up --wait db
sudo docker compose exec db psql -U postgres -d postgres -c 'SELECT version();'
sudo docker compose exec db psql -U postgres -d postgres
```

On first setup, enter the following lines individually in `psql`. Enter the separate application password at both prompts before continuing.

```sql
CREATE ROLE dead_air_app LOGIN;
\password dead_air_app
CREATE DATABASE dead_air OWNER dead_air_app;
\q
```

Verify the role over TCP and type its password at the prompt.

```bash
sudo docker compose exec db psql -h 127.0.0.1 -U dead_air_app -d dead_air -W -c 'SELECT current_database(), current_user;'
```

Install and check the app foundation from the repo root.

```bash
npm --prefix frontend ci
python -m venv backend/.venv-dead-air
backend/.venv-dead-air/bin/python -m pip install -r backend/requirements.txt
backend/.venv-dead-air/bin/python -m pip check
npm --prefix frontend audit
npm --prefix frontend run build
```

Environment variable names checked in the template are `FRONTEND_ORIGIN`, `NEXT_PUBLIC_API_URL`, and `POSTGRES_PASSWORD`. `DATABASE_URL` is planned for M1. Local prerequisites are Docker access, a GitHub account with repo access, a local `.env`, and a separate application role password. Demo accounts will be seeded during M1 and used in M2.

## Git state

- Repository `https://github.com/nhdimitrov23/liberhack.git`, branch `main`.
- Last verified commit before this checkpoint `327badf4842e813d990b307aa12efee19d9a4b88`, `Initialize project foundation`. Latest demo tag `demo-ok-1` points to that foundation.
- The kickoff docs, Docker setup, and this handoff belong to `Checkpoint: progress and handoff`. Verify its current SHA on the receiving laptop with `git log -1 --oneline` and match `HEAD` to `origin/main` after fetching.
- Local installations, `.env`, virtual environments, build caches, Docker volumes, and passwords stay on their own machines.

## Demo status

**Full booking and sponsor demo — No.** M1 first establishes the database. M2 provides authenticated slots and reservations. M3 completes the funded flow and sponsor totals.

**Foundation API check — Previously passed on Computer #1.** After installing and building on Arch, run the two commands below in separate shells from the repo root.

```bash
backend/.venv-dead-air/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

```bash
npm --prefix frontend run start -- --hostname 127.0.0.1 --port 3000
```

Open [Dead Air locally](http://127.0.0.1:3000) and check for **Връзката с API работи.** The API should also return HTTP 200 with `{"status":"ok"}`.

```bash
curl --fail --show-error --include -H 'Origin: http://127.0.0.1:3000' http://127.0.0.1:8000/health
```

After M3, sign in as the specialist, post a sponsored slot, book it as the person, then check that the sponsor sees one additional funded booking and a €40 simulated debit.
