# Dead Air

Dead Air is a coordination platform for funded, confidential appointments in specialists’ free slots. This foundation displays a live API connection check.

## PostgreSQL in Docker

Run the database commands from the repository root. The Compose service uses the official PostgreSQL 18.7 image, listens on `127.0.0.1:5432`, and stores data in a named volume. [Official PostgreSQL image](https://hub.docker.com/_/postgres)

### Windows CMD

Install and open Docker Desktop with the WSL 2 backend. In CMD, check that `docker version` shows a server and that `docker compose version` works. [Docker Desktop for Windows](https://docs.docker.com/desktop/setup/install/windows-install/)

```cmd
docker version
docker compose version
if not exist .env copy .env.example .env
notepad .env
```

Set `POSTGRES_PASSWORD` in `.env` to a private password for the container's `postgres` admin account. Save and close the editor. Git ignores `.env`.

```cmd
docker compose up --wait db
docker compose exec db psql -U postgres -d postgres -c "SELECT version();"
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

Set the private `POSTGRES_PASSWORD` in `.env` on the demo laptop.

```bash
sudo docker compose up --wait db
sudo docker compose exec db psql -U postgres -d postgres -c 'SELECT version();'
```

### Create the application database

Run `docker compose exec db psql -U postgres -d postgres` on Windows or `sudo docker compose exec db psql -U postgres -d postgres` on Arch. At the `postgres=#` prompt, run these lines one at a time on the first setup. For `\password`, enter a separate password for the application role and finish both prompts before running the next line.

```sql
CREATE ROLE dead_air_app LOGIN;
\password dead_air_app
CREATE DATABASE dead_air OWNER dead_air_app;
\q
```

The application connection will use database `dead_air`, user `dead_air_app`, and host `127.0.0.1` on port `5432`. Keep the application password private. M1 adds the application connection and migrations.

To stop the database, run `docker compose stop db` on Windows or `sudo docker compose stop db` on Arch. Start it again with `docker compose up --wait db`, using `sudo` on Arch. The volume keeps the database and roles between runs. The admin password in `.env` initializes a fresh volume.

## Windows CMD setup

Run all commands from the repository root. Use Node.js 24.18.0, npm 12.2.3, and Python 3.14.5.

```cmd
npm --prefix frontend ci
py -3.14 -m venv backend\.venv-dead-air
backend\.venv-dead-air\Scripts\python.exe -m pip install -r backend\requirements.txt
```

## Start both servers

Run the backend in one CMD window.

```cmd
backend\.venv-dead-air\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Run the frontend in another CMD window.

```cmd
npm --prefix frontend run dev -- --hostname 127.0.0.1 --port 3000
```

Open [the local frontend](http://127.0.0.1:3000) and look for **Връзката с API работи.** Use the address shown so the browser origin matches the backend CORS settings.

The frontend and API health check use local defaults. To change the frontend origin, set `FRONTEND_ORIGIN` in the backend’s CMD window before starting Uvicorn. To change the API origin, put `NEXT_PUBLIC_API_URL` in `frontend/.env.local` and restart Next.js. A value prefixed with `NEXT_PUBLIC_` is visible to browsers.

## Verify

```cmd
backend\.venv-dead-air\Scripts\python.exe -m pip check
npm --prefix frontend run build
curl.exe --fail --show-error --include -H "Origin: http://127.0.0.1:3000" http://127.0.0.1:8000/health
```

The health response should be HTTP 200 with `{"status":"ok"}` and an `Access-Control-Allow-Origin` header for the frontend origin. For the browser error check, stop Uvicorn and reload. The page should display **Връзката с API не е потвърдена.** Restart Uvicorn and reload to recheck the connection. The frontend needs network access at build time to fetch the Cyrillic and Latin font files that it serves locally.
