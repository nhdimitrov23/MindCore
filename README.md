# Mind Core

Mind Core is a Bulgarian web app for finding and reserving available specialist appointments. Funding amounts are illustrative. Flask serves the pages and JSON from the host computer. Docker Compose runs one service, PostgreSQL.

| Component | Address or name |
| --- | --- |
| Flask app | [127.0.0.1:8000](http://127.0.0.1:8000/) |
| Flask process check | [127.0.0.1:8000/health](http://127.0.0.1:8000/health) |
| PostgreSQL | `127.0.0.1:5432`, image `postgres:18.7`, Compose service `db` |
| Database and app user | `mind_core` and `mind_core_app` |
| PostgreSQL storage | Compose volume `postgres-data`, scoped to the local Compose project |

## 1. Open the shared repository

Install Git and Python 3.14 on the receiving computer. Use its own checkout folder. Run the project commands from the folder containing `compose.yaml`. This repository is private, so authenticate with a GitHub account that has access. [Python downloads](https://www.python.org/downloads/)

For a computer without a clone:

```text
git clone --branch main https://github.com/nhdimitrov23/liberhack.git
cd liberhack
```

For an existing clone, check that it is on `main` and that the working tree is clean before pulling:

```text
git status --short --branch
git pull --ff-only origin main
```

## 2. Install and start Docker

Use Docker Compose 2.23.1 or newer. The Compose file uses an inline config to create the application database role during the first PostgreSQL startup. Run `docker compose` as two words. [Compose config reference](https://docs.docker.com/reference/compose-file/configs/)

### Linux with Docker Engine and the Compose CLI

On **Arch Linux**, install Docker Engine and its Compose plugin if they are missing. [Arch Docker package](https://archlinux.org/packages/extra/x86_64/docker/) · [Arch Compose package](https://archlinux.org/packages/extra/x86_64/docker-compose/)

```bash
sudo pacman -Syu --needed docker docker-compose
```

On **Ubuntu or Debian**, follow the distribution's Docker Engine guide to configure the official apt repository. The package install step includes the Compose plugin. [Ubuntu guide](https://docs.docker.com/engine/install/ubuntu/) · [Debian guide](https://docs.docker.com/engine/install/debian/)

```bash
sudo apt update
sudo apt install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```

On **Fedora**, configure Docker's package repository using its Fedora guide, then install the Engine and plugin. For other distributions, use the matching Engine installation instructions. [Fedora guide](https://docs.docker.com/engine/install/fedora/) · [Supported Linux platforms](https://docs.docker.com/engine/install/)

```bash
sudo dnf install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```

Start and check the engine:

```bash
sudo systemctl start docker.service
sudo docker version
sudo docker compose version
```

Look for a **Server** section in `docker version`. The Linux commands in this guide use `sudo` for a system-wide engine. If your account already has access to the Docker socket, run them without `sudo`.

### macOS with Docker Desktop

1. Use **Apple menu → About This Mac** to check whether the computer has an Apple chip or an Intel processor. Download the matching installer. [Docker Desktop for Mac](https://docs.docker.com/desktop/setup/install/mac-install/)
2. Open `Docker.dmg`, drag **Docker** to **Applications**, then open Docker from **Applications**. Complete the first-run setup and wait for the engine to start.
3. Open a new Terminal window in the checkout. If `docker` is missing from the shell, finish the CLI tools setup in Docker Desktop and reopen Terminal. [Docker Desktop Mac permissions and CLI setup](https://docs.docker.com/desktop/setup/install/mac-permission-requirements/)

```bash
docker version
docker compose version
```

### Windows with Docker Desktop and WSL 2

1. Check the Windows and virtualization requirements for your machine and choose the appropriate installer. Use the **WSL 2** backend for this guide. [Docker Desktop for Windows](https://docs.docker.com/desktop/setup/install/windows-install/) · [Docker's WSL 2 setup](https://docs.docker.com/desktop/features/wsl/)
2. If WSL is missing, open an administrator Command Prompt and install it. Restart Windows if prompted. [Microsoft WSL commands](https://learn.microsoft.com/en-us/windows/wsl/basic-commands)

   ```cmd
   wsl --install --no-distribution
   ```

3. Update WSL and check its version.

   ```cmd
   wsl --update
   wsl --version
   ```

4. Install and open Docker Desktop from the Start menu. In **Settings → General**, use the **WSL 2 based engine** if that setting is available. If Docker Desktop is running Windows containers, use its notification-area menu to switch to **Linux containers**. Keep Docker Desktop running and open a new Command Prompt in the checkout. [Docker Desktop for Windows](https://docs.docker.com/desktop/setup/install/windows-install/)

```cmd
docker version
docker compose version
```

On macOS and Windows, Docker Desktop includes Compose. Once the server is running, use the Compose commands below from Terminal or CMD to create the project. In Docker Desktop, the **Containers** view shows the project and its `db` container. Open that container for status and logs. The **Volumes** view lists the project's PostgreSQL volume. [Docker Desktop container view](https://docs.docker.com/desktop/use-desktop/container/)

## 3. Restore the private .env file

Put the backed-up `.env` in this computer's clone beside `compose.yaml`. Use a plain UTF-8 file. On Windows check the full filename, including its extension. Use `git check-ignore .env` from the clone root to confirm Git ignores it.

If this machine has no backup, copy [.env.example](.env.example) to `.env`. The template contains fictional values. Choose private passwords in `.env` before the first startup and update the URL to match the application password.

Linux or macOS:

```bash
sh -c 'umask 077; test -e .env || cp .env.example .env'
```

Windows CMD:

```cmd
if not exist .env copy .env.example .env
```

| Variable | How it is used |
| --- | --- |
| `POSTGRES_PASSWORD` | Password for the `postgres` administrator on first initialization. |
| `MIND_CORE_APP_PASSWORD` | Password for the dedicated `mind_core_app` login on first initialization. |
| `DATABASE_URL` | Connection string used by Flask, migrations, seeding, and tests. Use the app password in the URL. |

Use `postgresql://mind_core_app:<url-encoded-app-password>@127.0.0.1:5432/mind_core` as the URL shape. Replace the password placeholder with the same password used for `MIND_CORE_APP_PASSWORD`. Percent-encode reserved characters in the URL password component, such as `@` as `%40`. Keep `DATABASE_URL` on one unquoted line as shown in the template so the shell commands below can read it. Compose accepts single-quoted literal values for the two Docker password entries when needed. [PostgreSQL connection URI](https://www.postgresql.org/docs/current/libpq-connect.html#LIBPQ-CONNSTRING) · [Compose environment file syntax](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/)

An initialized PostgreSQL volume keeps the credentials and data already written to it. Use the credentials for that volume. On a new computer with a backup from the previous release, keep the passwords and use the variable and connection names above. The startup steps then initialize that computer's own local data. [Official PostgreSQL image](https://hub.docker.com/_/postgres)

### Upgrade an existing local PostgreSQL volume

Use the same Compose project name as the existing installation. Back up its PostgreSQL database and private `.env`, stop Flask, and disconnect database clients. In `.env`, rename `DEAD_AIR_APP_PASSWORD` to `MIND_CORE_APP_PASSWORD` and keep the password value. If you configured hosted Flask settings, rename the `DEAD_AIR_` prefix to `MIND_CORE_` in the service environment and keep the existing settings, including the signing secret.

Start the database using the existing volume. On Linux, use `sudo` if your Docker setup requires it.

```text
docker compose up --wait db
docker compose exec db psql -X -v ON_ERROR_STOP=1 -U postgres -d postgres
```

Run these commands once for a volume that still uses the previous names. At the password prompts, enter the private value of `MIND_CORE_APP_PASSWORD`.

```sql
BEGIN;
ALTER ROLE dead_air_app RENAME TO mind_core_app;
ALTER DATABASE dead_air RENAME TO mind_core;
\password mind_core_app
COMMIT;
\q
```

Update the username and database name in `.env` and any exported `DATABASE_URL`. Continue with the connection check and migrations below. Migration 025 moves the three seeded demo logins to `@mind-core.example` and preserves their passwords, account IDs, bookings, and funding records. Use the new addresses on the next sign-in. Refresh any forms left open before the upgrade.

## 4. Start and verify PostgreSQL

Run the commands from the clone root. Compose pulls `postgres:18.7` if needed. For an empty volume it initializes `mind_core`, creates the non-superuser `mind_core_app`, and makes that role the database owner.

**Linux**

```bash
sudo docker compose config --quiet
sudo docker compose up --wait db
sudo docker compose ps db
sudo docker compose port db 5432
```

**macOS Terminal or Windows CMD**

```text
docker compose config --quiet
docker compose up --wait db
docker compose ps db
docker compose port db 5432
```

Expect one service named `db` with status **healthy** and the published address `127.0.0.1:5432`. `up --wait` leaves it running in the background. The PostgreSQL client is included in the container, so you can check the app login without installing a separate client. Use the `MIND_CORE_APP_PASSWORD` value when prompted. On Linux, prefix the command with `sudo` if you used it above. [Compose up reference](https://docs.docker.com/reference/cli/docker/compose/up/)

```text
docker compose exec db psql -h 127.0.0.1 -p 5432 -U mind_core_app -d mind_core -W -c "SELECT current_database(), current_user;"
```

The result should be `mind_core` and `mind_core_app`. In the host's **pgAdmin 4 Desktop**, use the same connection:

| pgAdmin field | Value |
| --- | --- |
| Name on the General tab | `Mind Core Local` or another local label |
| Host name/address | `127.0.0.1` |
| Port | `5432` |
| Maintenance database | `mind_core` |
| Username | `mind_core_app` |
| Password | The app role password from `MIND_CORE_APP_PASSWORD` |

### Logs, stopping, and common errors

The examples below use the same Compose project. Prefix the Docker commands with `sudo` on Linux if needed.

```text
docker compose logs --tail=80 db
docker compose stop db
```

Use `stop db` when you want to leave the database offline and retain its volume. Run `docker compose up --wait db` again to resume it. For a previously initialized setup, use its original checkout folder or Compose project name so it selects the same volume.

| Symptom | What to check |
| --- | --- |
| Docker cannot connect to the daemon | On Linux, start `docker.service` and use `sudo` if the socket requires it. On Desktop, open the app, wait for the engine, then run `docker version` again. |
| Compose says a required variable is missing | Check that the file is named exactly `.env` and sits beside `compose.yaml`. Check the two password entries and run `docker compose config --quiet`. |
| Host port `5432` is already allocated | Check the existing project with `docker compose ps db`. Use `docker ps` and the host's process tools to identify what is using that port before starting the database. |
| PostgreSQL is healthy but login fails | Check that the client uses `mind_core_app` on `mind_core`, and that the URL matches the password stored in this machine's volume. For a URL with reserved characters, check percent-encoding. |
| A legacy volume is missing the app role | Inspect the role and database before changing ownership or credentials. See the recovery notes below. |

To check who is listening on port 5432, use `sudo ss -ltnp 'sport = :5432'` on Linux, `lsof -nP -iTCP:5432 -sTCP:LISTEN` on macOS, or `netstat -ano | findstr ":5432"` in Windows CMD.

### Inspect a legacy PostgreSQL volume

For an older volume created before the project bootstrap, open the PostgreSQL admin prompt using the container's local connection:

```text
docker compose exec db psql -U postgres -d postgres
```

Inspect existing objects with `\du mind_core_app` and `\l mind_core`. If the role is missing, run `CREATE ROLE mind_core_app LOGIN;` and set its password with `\password mind_core_app`. If the database is missing, run `CREATE DATABASE mind_core OWNER TO mind_core_app;`. If the existing `mind_core` database is meant for this app and has the wrong owner, run `ALTER DATABASE mind_core OWNER TO mind_core_app;`. Exit with `\q`. Keep `MIND_CORE_APP_PASSWORD` and `DATABASE_URL` in sync with the actual app role password.

## 5. Set up and run Flask

Flask runs using Python 3.14 on the host. Create the virtual environment once per computer. Activate it in each terminal where you run Python project commands.

**Linux Bash or macOS Terminal**

```bash
python3.14 -m venv backend/.venv-mind-core
source backend/.venv-mind-core/bin/activate
```

In **Fish**, use `source backend/.venv-mind-core/bin/activate.fish` after creating the environment.

**Windows CMD**

```cmd
py -3.14 -m venv backend\.venv-mind-core
backend\.venv-mind-core\Scripts\activate.bat
```

Install the pinned dependencies in the activated environment:

```text
python -m pip install -r backend/requirements.txt
python -m pip check
```

Compose and Mind Core read the project’s `.env` file. An exported `DATABASE_URL` overrides the value in the file. The following optional commands export the unquoted `DATABASE_URL=...` line from the file without displaying it.

**Bash or zsh**

```bash
export DATABASE_URL="$(sed -n 's/^DATABASE_URL=//p' .env | tr -d '\r')"
```

**Fish**

```fish
set -gx DATABASE_URL (sed -n 's/^DATABASE_URL=//p' .env | tr -d '\r')
```

**Windows CMD, entered at the prompt**

```cmd
for /f "usebackq tokens=1,* delims==" %A in (".env") do @if "%A"=="DATABASE_URL" set "DATABASE_URL=%B"
```

The CMD example uses the interactive `%A` syntax. [Windows FOR command](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/for)

Apply the database migrations:

```text
python -m backend.db migrate
```

### Set up the demo account password

On a fresh database, run this from the activated environment:

```text
python -m backend.db seed
```

At the prompt, enter a demo sign-in password of at least 12 characters. The terminal hides your input. The seed gives all three fictional accounts the password you enter.

| Demo role | Sign-in email |
| --- | --- |
| Participant | `person@mind-core.example` |
| Specialist | `specialist@mind-core.example` |
| Sponsor | `sponsor@mind-core.example` |

Use the seed password on the Flask sign-in page. The two passwords in `.env` are for PostgreSQL. If the demo accounts already exist, the seed preserves their passwords and the fund balance, so use the original demo sign-in password.

### Create the first administrator

After migrating, run this once with a dedicated administrator email:

```text
python -m backend.db create-admin admin@example.com
```

The command prompts for a password of at least 12 characters. Sign in through the normal form to open the admin dashboard. Keep real user details out of rehearsals.

### Start Flask

Start the app in that terminal:

```text
python -m flask --app backend.main run --host 127.0.0.1 --port 8000
```

The homepage links to sign-in, registration, session types, the therapist map, and volunteering. Adults can register as participants, therapists, or volunteer applicants. Volunteer applicants can book as participants while an administrator reviews their application. Approved volunteers can choose to appear in the volunteer directory.

Therapists submit profile changes for administrator approval. The directory and appointment publishing use the last approved details. Therapists can offer online or in-person appointments, or both. In-person listings can show a public office pin and directions such as the entrance, floor, and office number. Online-only profiles have no office fields. The interactive map loads on request and uses Leaflet and OpenStreetMap. The address list works without the map tiles. [Leaflet installation](https://leafletjs.com/download) · [OpenStreetMap tile policy](https://operations.osmfoundation.org/policies/tiles/)

Administrators can review therapist and volunteer applications, see upcoming bookings, create sponsor accounts and adjust their simulated budgets. Removing an account revokes access and keeps any linked history. Participants can find and book an appointment by therapist, UTC date, start time and booking type. They can ask one therapist for a new time or check others at the same time. A therapist can propose a published slot for the participant to book. Therapists see who booked and when, and can cancel before the start. The participant sees the cancellation on their dashboard, and sponsor funds reserved for the appointment are restored. Participants and therapists can open a private scheduling conversation from a shared booking.

Open [Mind Core](http://127.0.0.1:8000/) and check [the health endpoint](http://127.0.0.1:8000/health) for `{"status":"ok"}`. Sign in with a seeded profile to confirm that Flask can also reach PostgreSQL. Press **Ctrl+C** to stop Flask. On future runs, start Docker and `db`, activate the virtual environment, export the URL, and start Flask again.

### Security settings for a hosted instance

The local workflow uses loopback addresses and a temporary form-signing key. Apply the database migrations before running the app so sign-in and registration can use PostgreSQL-backed request limits.

For an HTTPS deployment, set `MIND_CORE_PUBLIC_ORIGIN` to the exact public origin, such as `https://mind-core.example`. Set a stable, independently generated `MIND_CORE_SECRET_KEY` of at least 32 characters in the service environment. Serve through a production WSGI server with debug mode disabled. The app checks the hostname and HTTPS origin and marks both cookies Secure in this mode.

Set `MIND_CORE_TRUST_PROXY=1` only when a single trusted reverse proxy is the only client that can reach the WSGI server. That proxy must preserve the public Host and overwrite X-Forwarded-For and X-Forwarded-Proto. Otherwise leave proxy trust off. [Flask security guidance](https://flask.palletsprojects.com/en/stable/web-security/) · [Flask proxy configuration](https://flask.palletsprojects.com/en/stable/deploying/proxy_fix/)

## 6. Verify the app and rehearse the demo

Run the full test suite from the activated environment with PostgreSQL running and `DATABASE_URL` available in `.env` or the shell. The database tests create and clean up disposable schemas.

```text
python -m unittest discover -s backend -v
```

### Try a sponsored booking

Start PostgreSQL and Flask with the current migrations applied. For a fresh database, [seed the demo accounts](#set-up-the-demo-account-password) and [create a demo administrator](#create-the-first-administrator). The steps below use the seeded sponsor, approved specialist, and participant.

1. At [Mind Core](http://127.0.0.1:8000/), sign in as the demo administrator and open **Заявки за подкрепа, ваучери и пакети**. Enter `person@mind-core.example` and an unused fictional code such as `DEMO-FIRST`. Select **Ваучер за първа среща** and click **Издайте**. Confirm the code appears under **Последно издадени кодове**. The voucher belongs to the selected participant. For a rehearsal on an existing database, use a fictional participant with no prior uncancelled booking and issue the code to that account.
2. Select **Към администрацията**, sign out, and sign in as `sponsor@mind-core.example`. Note **Наличност във фонда** and **Финансирани резервации**. For the single-sponsor rehearsal, the fund needs at least €40.
3. Sign out and sign in as `specialist@mind-core.example`. Publish a future UTC slot of type **Стандартен** and look for **Часът е публикуван.** Note the slot's UTC date and start time.
4. Sign out and sign in as the participant. Select the slot's UTC date on the calendar and click its start time. Enter the code in **Ваучер за първа среща** and select **Прегледайте сумата**. Check that the session subtotal is €0 and the total due is the €1 commitment fee.
5. Select **Попълни демо карта** and then **Плати 1 €**. The receipt should show **Резервацията е потвърдена** and **Общо демо плащане** of €1. Select **Към резервациите** and check that the slot appears under **Вашите резервации**.
6. Sign back in as the sponsor. For a fresh seed with one sponsor, the simulated balance should go from €400 to €360 and the funded count from 0 to 1. If several sponsors cover the booking, their balances should fall by €40 in total.

Standard and reduced sessions cost €40 and €20 respectively. The €1 commitment fee applies only when a first-session voucher is redeemed. Participants with a voucher can also use it for a specialist-donated slot. Prepaid credits and course purchases carry no added fee. All prices and transactions are simulated.

### Try the support and matching flows

On the session prices page, **Вижте ваучерите и отстъпките** opens financial support. Participants can request a first-session voucher or a discount for a specific course under **Подкрепа според бюджета ви**. They declare a maximum amount they can afford. An administrator approves or declines the request based on the amount and available funds. Approval reserves support and publishes a private, account-bound code. It expires after 14 days.

In local mode, open **Дарете**, enter an amount, use **Попълни демо карта**, and confirm the simulated payment. Only a successful checkout credits the common fund. The admin dashboard shows how much of that fund went to appointments and packages, and lists partnership inquiries from **Партньорства**. On a hosted instance the donation page directs visitors to contact the team for funding arrangements.

The **Каталог на специалистите** lists approved profiles with links to their available hours. Use **Карта** to browse office locations. From **Анонимни заявки**, participants can choose a therapy topic and write a fictional description for the rehearsal. Only approved specialists can see the topic and description under a random request number. Participants can open a specialist’s profile before accepting or dismissing an offer. Closing a request removes its description. The booking chat is a separate workflow. Refresh to see new messages.

### Jury rehearsal on Arch Linux

Check that the current fund has at least €40. Pick a future slot that does not overlap with a prior rehearsal and note its UTC date. Keep the shared fictional-account password with the laptop operator. Cite the public sources in the [claims ledger](docs/CLAIMS.md) and describe the profiles, prices, and transactions as simulated.

The 28 November 2026 M6 rehearsal used Python 3.14.10, PostgreSQL 18.7, and Chromium on Arch Linux. A fresh virtual environment installed the requirements. The CLI applied two migrations to a disposable schema, applied zero on the second run, and seeded three fictional profiles. The booking changed the fund from €400 to €360 and the funded count from 0 to 1.

To repeat the dependency audit, run `pip-audit --strict --vulnerability-service pypi --requirement backend/requirements.txt` with pip-audit in a separate virtual environment. [pip-audit](https://pypi.org/project/pip-audit/)

See the [approved specification](docs/SPEC.md) and the [current handoff](docs/HANDOFF.md).
