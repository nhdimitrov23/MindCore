# Dead Air

Dead Air is a coordination platform for funded, confidential appointments in specialists’ free slots. This foundation displays a live API connection check.

## PostgreSQL in Docker

Run the database commands from the repository root with Docker Compose 2.23.1 or later. Compose starts one PostgreSQL 18.7 container on `127.0.0.1:5432` with a named volume. On an empty volume it creates `dead_air` and its dedicated non-superuser owner, `dead_air_app`. [Official PostgreSQL image](https://hub.docker.com/_/postgres)

### Windows CMD

Install and open Docker Desktop with the WSL 2 backend. In CMD, check that `docker version` shows a server and that `docker compose version` works. [Docker Desktop for Windows](https://docs.docker.com/desktop/setup/install/windows-install/)

```cmd
docker version
docker compose version
if not exist .env copy .env.example .env
notepad .env
```

In the local `.env`, set `POSTGRES_PASSWORD` for the `postgres` admin account and a different `DEAD_AIR_APP_PASSWORD` for `dead_air_app`. Save and close the editor. Git ignores `.env`.

```cmd
docker compose up --wait db
docker compose exec db psql -h 127.0.0.1 -U dead_air_app -d dead_air -W -c "SELECT current_database(), current_user;"
```

### Arch Linux demo laptop

Install Docker Engine and Compose, then start the Docker service. Run the install ahead of rehearsal. [Arch Docker package](https://archlinux.org/packages/extra/x86_64/docker/) · [Arch Docker Compose package](https://archlinux.org/packages/extra/x86_64/docker-compose/)

```bash
sudo pacman -Syu --needed docker docker-compose
sudo systemctl enable --now docker.service
sudo docker version
sudo docker compose version
test -f .env || cp .env.example .env
```

In the local `.env`, set `POSTGRES_PASSWORD` for the admin account and a separate `DEAD_AIR_APP_PASSWORD` for the app role.

```bash
sudo docker compose up --wait db
psql -h 127.0.0.1 -U dead_air_app -d dead_air -W -c 'SELECT current_database(), current_user;'
```

At the prompt use the app role password. The result should show `dead_air` and `dead_air_app`.

### Existing volumes

PostgreSQL initializes the database, role, and passwords only on an empty volume. If the existing volume already has `dead_air` and `dead_air_app`, put that role's current password in `DEAD_AIR_APP_PASSWORD` and keep using the volume.

If an older volume was started before the database and role were created, open the admin prompt with `docker compose exec db psql -U postgres -d postgres` (prefix it with `sudo` on Arch). Run the missing setup commands one at a time. Use the app password at the `\password` prompt.

```sql
CREATE ROLE dead_air_app LOGIN;
\password dead_air_app
CREATE DATABASE dead_air OWNER dead_air_app;
\q
```

If the database already exists without the expected owner, run `ALTER DATABASE dead_air OWNER TO dead_air_app;` from the admin prompt. Stop the container with `docker compose stop db` (or `sudo docker compose stop db` on Arch) to retain the volume and its data.

## Windows CMD setup

Run all commands from the repository root. Use Node.js 24.18.0, npm 12.2.3, and Python 3.14.5.

```cmd
npm --prefix frontend ci
py -3.14 -m venv backend\.venv-dead-air
backend\.venv-dead-air\Scripts\python.exe -m pip install -r backend\requirements.txt
```

## Arch Linux app setup

Run these commands from the repository root. The app was checked on Arch with Node.js 24.22.3, npm 12.2.3, and Python 3.14.10.

```bash
npm --prefix frontend ci
python -m venv backend/.venv-dead-air
backend/.venv-dead-air/bin/python -m pip install -r backend/requirements.txt
```

## Apply migrations and seed the demo

After starting PostgreSQL and installing application dependencies, set `DATABASE_URL` in the shell that runs the backend commands. Use the form `postgresql://dead_air_app:<url-encoded-password>@127.0.0.1:5432/dead_air`. The Python commands read the shell variable. Use the app role password from `DEAD_AIR_APP_PASSWORD` in the URL. Compose reads both database passwords from the root `.env`.

In Bash on Arch Linux, enter the URL at the hidden prompt.

```bash
read -r -s -p 'DATABASE_URL: ' DATABASE_URL
printf '\n'
export DATABASE_URL
backend/.venv-dead-air/bin/python -m backend.db migrate
backend/.venv-dead-air/bin/python -m backend.db seed
backend/.venv-dead-air/bin/python -m unittest backend.test_database -v
```

On Windows CMD, enter the URL at the prompt in a private terminal. CMD shows the input.

```cmd
set /p "DATABASE_URL=Enter DATABASE_URL: "
backend\.venv-dead-air\Scripts\python.exe -m backend.db migrate
backend\.venv-dead-air\Scripts\python.exe -m backend.db seed
backend\.venv-dead-air\Scripts\python.exe -m unittest backend.test_database -v
```

The seed prompts for a local demo password of at least 12 characters and creates fictional accounts for the person, specialist, and sponsor, plus a simulated fund. It stores salted password hashes. Rerunning the seed preserves existing accounts and any fund balance. The integration tests run in a temporary schema in the local database and remove it on exit. They leave the demo accounts, bookings, and fund untouched.

Run migrations from `backend/migrations/` in filename order through the command above. Once a migration has run, add a new numbered file for future schema changes.

## Start both servers

Run the backend in one terminal.

**Arch Linux**

```bash
backend/.venv-dead-air/bin/python -m flask --app backend.main run --host 127.0.0.1 --port 8000
```

**Windows CMD**

```cmd
backend\.venv-dead-air\Scripts\python.exe -m flask --app backend.main run --host 127.0.0.1 --port 8000
```

Run the frontend in a second terminal on either platform.

```text
npm --prefix frontend run dev -- --hostname 127.0.0.1 --port 3000
```

Open [the local frontend](http://127.0.0.1:3000) and look for **Връзката с API работи.** Use the address shown so the browser origin matches the backend CORS settings.

The frontend and API health check use local defaults. To change the frontend origin, set `FRONTEND_ORIGIN` in the backend terminal before starting Flask. To change the API origin, put `NEXT_PUBLIC_API_URL` in `frontend/.env.local` and restart Next.js. A value prefixed with `NEXT_PUBLIC_` is visible to browsers.

## Verify the app

Run the build with the frontend dev server stopped. Start both servers before the health request.

**Arch Linux**

```bash
backend/.venv-dead-air/bin/python -m pip check
backend/.venv-dead-air/bin/python -m unittest backend.test_api -v
npm --prefix frontend run build
curl --fail --show-error --include -H 'Origin: http://127.0.0.1:3000' http://127.0.0.1:8000/health
```

**Windows CMD**

```cmd
backend\.venv-dead-air\Scripts\python.exe -m pip check
backend\.venv-dead-air\Scripts\python.exe -m unittest backend.test_api -v
npm --prefix frontend run build
curl.exe --fail --show-error --include -H "Origin: http://127.0.0.1:3000" http://127.0.0.1:8000/health
```

Open [the health endpoint](http://127.0.0.1:8000/health) directly to inspect the API response. The health response should be HTTP 200 with `{"status":"ok"}` and an `Access-Control-Allow-Origin` header for the frontend origin. For the browser error check, stop Flask and reload. The page should display **Връзката с API не е потвърдена.** Restart Flask and reload to recheck the connection. The frontend needs network access at build time to fetch the Cyrillic and Latin font files that it serves locally.
