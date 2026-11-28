# Dead Air

Dead Air is a Bulgarian prototype for coordinating funded, confidential appointments in specialists’ free slots. The current build includes seeded sign-in, slot publishing, browsing by UTC date and booking type, and aggregate sponsor totals. See the [approved specification](docs/SPEC.md) and [handoff](docs/HANDOFF.md).

The original split frontend and API were consolidated into one Python Flask app. Flask renders Jinja templates, serves plain CSS, and returns JSON. There is no separate frontend build or server. [Decisions](docs/DECISIONS.md)

| Service | Local address | Purpose |
| --- | --- | --- |
| Flask | [127.0.0.1:8000](http://127.0.0.1:8000/) | `GET /` renders the Bulgarian status page. `GET /how-it-works` explains the demo. `GET /health` returns `{"status":"ok"}`. |
| PostgreSQL 18.7 | `127.0.0.1:5432` | Docker Compose service `db`. Data stays in the named volume `postgres-data`. |

## Run the app

Run all commands from the root of your clone. Use Python 3.14. The backend versions are pinned in [backend/requirements.txt](backend/requirements.txt). The homepage and health endpoint work before PostgreSQL is set up. Connect PostgreSQL and export `DATABASE_URL` in the Flask terminal to use sign-in, booking, and sponsor views.

### Arch Linux (Bash or Fish)

Create the virtual environment and install packages once per checkout. Run the last command to start an existing setup.

```bash
python -m venv backend/.venv-dead-air
backend/.venv-dead-air/bin/python -m pip install -r backend/requirements.txt
backend/.venv-dead-air/bin/python -m flask --app backend.main run --host 127.0.0.1 --port 8000
```

### Windows CMD

```cmd
py -3.14 -m venv backend\.venv-dead-air
backend\.venv-dead-air\Scripts\python.exe -m pip install -r backend\requirements.txt
backend\.venv-dead-air\Scripts\python.exe -m flask --app backend.main run --host 127.0.0.1 --port 8000
```

Leave the terminal running and open [Dead Air](http://127.0.0.1:8000/). You should see **Приложението работи.** Open [the health endpoint](http://127.0.0.1:8000/health) to inspect the JSON. This check confirms Flask is responding. It does not query the database. Press **Ctrl+C** to stop Flask.

### Verify the app

Run the route tests from the clone root. On Arch:

```bash
backend/.venv-dead-air/bin/python -m pip check
backend/.venv-dead-air/bin/python -m unittest backend.test_api -v
```

On Windows CMD:

```cmd
backend\.venv-dead-air\Scripts\python.exe -m pip check
backend\.venv-dead-air\Scripts\python.exe -m unittest backend.test_api -v
```

The route tests cover the homepage, stylesheet, demo help page, and JSON health response.

## PostgreSQL in Docker

Use Docker Compose 2.23.1 or later. On an empty volume, Compose creates the application database `dead_air` and its dedicated non-superuser owner `dead_air_app`. [Official PostgreSQL image](https://hub.docker.com/_/postgres)

Create a private `.env` from [.env.example](.env.example) on each computer. Git ignores the real `.env`.

| Variable | What to set |
| --- | --- |
| `POSTGRES_PASSWORD` | The password for the container’s `postgres` admin account. Set it in `.env` before starting Compose. |
| `DEAD_AIR_APP_PASSWORD` | A separate password for `dead_air_app`. Set it in `.env` before starting Compose. |
| `DATABASE_URL` | The application connection string. Export it in the terminal that runs Flask and the Python database commands below. |

### Arch Linux

Install Docker Engine and Compose if needed. [Arch Docker package](https://archlinux.org/packages/extra/x86_64/docker/) · [Arch Docker Compose package](https://archlinux.org/packages/extra/x86_64/docker-compose/)

```bash
sudo pacman -Syu --needed docker docker-compose
```

Start Docker and check that `sudo docker version` includes a **Server** section.

```bash
sudo systemctl start docker.service
sudo docker version
sudo docker compose version
bash -c 'umask 077; test -e .env || cp .env.example .env'
nano .env
```

Fill in both password entries, save, then start the database.

```bash
sudo docker compose up --wait db
sudo docker compose ps db
```

### Windows CMD

Install Docker Desktop with the WSL 2 backend if needed. Open Docker Desktop and wait for the engine to start. [Docker Desktop for Windows](https://docs.docker.com/desktop/setup/install/windows-install/)

```cmd
docker version
docker compose version
if not exist .env copy .env.example .env
notepad .env
```

Fill in both password entries, save, then start the database.

```cmd
docker compose up --wait db
docker compose ps db
```

### Connect to the database

The container should show **healthy**. If you have `psql` installed on the host, run this and enter the application role password. The result should show `dead_air` and `dead_air_app`.

```text
psql -h 127.0.0.1 -p 5432 -U dead_air_app -d dead_air -W -c "SELECT current_database(), current_user;"
```

To connect with pgAdmin 4 Desktop, register a server with host `127.0.0.1`, port `5432`, maintenance database `dead_air`, username `dead_air_app`, and the password from `DEAD_AIR_APP_PASSWORD`. This uses the existing PostgreSQL container.

### Existing volumes

An initialized volume retains its database, users, and stored passwords. When reusing it, keep the current credentials in your local configuration. Editing `.env` does not rotate the stored passwords.

If an older volume lacks the application role or database, open the admin prompt with `docker compose exec db psql -U postgres -d postgres` (prefix with `sudo` on Arch). Run the commands for the missing items and enter the app password when prompted.

```sql
CREATE ROLE dead_air_app LOGIN;
\password dead_air_app
CREATE DATABASE dead_air OWNER dead_air_app;
\q
```

If `dead_air` already exists with a different owner, run `ALTER DATABASE dead_air OWNER TO dead_air_app;` from the admin prompt. Use `docker compose stop db` (or `sudo docker compose stop db` on Arch) to stop the container and retain the volume.

## Apply migrations and seed the demo

With PostgreSQL running, set `DATABASE_URL` in the shell that will start Flask and run the Python database commands. Use `postgresql://dead_air_app:<url-encoded-app-password>@127.0.0.1:5432/dead_air`, substituting the app role password. Putting the URL in `.env` alone does not export it to Python.

In **Bash**, paste the full URL at the hidden prompt.

```bash
read -r -s -p 'DATABASE_URL: ' DATABASE_URL
printf '\n'
export DATABASE_URL
```

In **Fish**, paste the full URL at the hidden prompt.

```fish
read --silent --prompt-str 'DATABASE_URL: ' --export DATABASE_URL
```

If the URL is already saved as an unquoted `DATABASE_URL` entry in the local `.env`, Fish can load it directly.

```fish
set -gx DATABASE_URL (sed -n 's/^DATABASE_URL=//p' .env)
```

In **Windows CMD**, paste the URL in a private terminal. CMD displays input.

```cmd
set /p "DATABASE_URL=Enter DATABASE_URL: "
```

In the same terminal, run these steps on Arch:

```bash
backend/.venv-dead-air/bin/python -m backend.db migrate
backend/.venv-dead-air/bin/python -m backend.db seed
backend/.venv-dead-air/bin/python -m unittest backend.test_api backend.test_m2 backend.test_database backend.test_m3 -v
```

On Windows CMD:

```cmd
backend\.venv-dead-air\Scripts\python.exe -m backend.db migrate
backend\.venv-dead-air\Scripts\python.exe -m backend.db seed
backend\.venv-dead-air\Scripts\python.exe -m unittest backend.test_api backend.test_m2 backend.test_database backend.test_m3 -v
```

Migrations run in filename order under `backend/migrations/`. A second run applies zero files. Add a new numbered file for future schema changes.

The seed prompts for a demo password of at least 12 characters and creates the fictional person, specialist, and sponsor accounts and a simulated fund. Rerunning it preserves existing accounts and balances. Database tests use and remove their own temporary schemas. They cover migration and seed repeatability, booking limits, and sponsor funding.

## Try the sponsored booking demo

After the database is configured and Flask is running, open [Dead Air](http://127.0.0.1:8000/). Use the demo login password chosen during seeding.

1. Sign in as `sponsor@dead-air.example` and note the fund balance and funded booking count.
2. Sign out, sign in as `specialist@dead-air.example`, and publish a future UTC slot with type **Финансиран**. The page shows **Часът е публикуван.**
3. Sign out and sign in as `person@dead-air.example`. Choose the slot's **Дата (UTC)** and type **Финансиран**, then select **Покажете часовете**. Check the proposed €1 platform fee and the €40 covered by the fund. Reserve it and look for **Резервацията е потвърдена.** The slot appears under **Вашите резервации**.
4. Sign back in as the sponsor. The fund should be €40 lower and the funded count one higher. A fresh demo fund goes from €400 to €360 on its first sponsored booking.

The [approved specification](docs/SPEC.md#scope) lists the four prices. Standard, reduced, and donated bookings leave sponsor totals as they were. Sponsored slots display an unavailable message when the fund cannot cover the specialist payment.

## Jury rehearsal on Arch Linux

1. Start the Compose database, export `DATABASE_URL`, and start Flask on `127.0.0.1:8000`. Open the [health endpoint](http://127.0.0.1:8000/health) and sign in to confirm the database connection. Keep the shared demo password with the laptop operator.
2. Check that the sponsor fund has at least €40. Pick a future slot that does not overlap a previous rehearsal and note its UTC date for the participant filter. Follow the sponsored booking steps above and compare the sponsor totals before and after.
3. Explain that the profiles, prices, and transactions are simulated. Cite the two public sources in the [claims ledger](docs/CLAIMS.md) when introducing the Bulgarian case.

The 28 November 2026 rehearsal used Python 3.14.10, PostgreSQL 18.7, and Chromium on Arch Linux. A fresh virtual environment installed the app's requirements. The CLI applied two migrations to a disposable schema, applied zero on the second run, and seeded three fictional profiles. The booking changed the fund from €400 to €360 and the funded count from 0 to 1.

To repeat the dependency audit, run `pip-audit --strict --vulnerability-service pypi --requirement backend/requirements.txt` with [pip-audit](https://pypi.org/project/pip-audit/) installed in a separate virtual environment.
