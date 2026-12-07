# linkedin-plugin

LinkedIn for AI agents: an MCP server that is safe by default (drafts only), with two-step or direct publishing, a local scheduling queue and skills for writing posts. It works with any agent that speaks MCP, and also ships as a Claude Code plugin.

Portugues: [README.pt-BR.md](README.pt-BR.md). The guides in `docs/` are in Portuguese.

> Status: text and link posts are published through the API; image, PDF carousel, poll and video are saved as drafts and queued but not published yet. Not yet tested against a real LinkedIn account. See [docs/publicacao.md](docs/publicacao.md).

## What it does

- Creates posts of type text, image, link, document (PDF carousel), poll and video.
- Keeps drafts locally and schedules posts in a local queue (`run-due` publishes what is due).
- Publishes in the mode you choose: `draft`, `two-step` or `direct`.
- Uses the official LinkedIn API by default. A browser backend exists, but it is optional and off.

## Modes

| Mode | What the agent can do |
|---|---|
| `draft` (default) | Create and store drafts. Nothing reaches LinkedIn. |
| `two-step` | Prepare a request. You publish by running `confirm.py` in the terminal and typing `publicar`. |
| `direct` | Publish by itself. Meant for autonomous agents. Must be chosen explicitly. |

The publishing tools do not exist in a mode that does not allow them.

## Browser backend (optional, off)

`LINKEDIN_BACKEND=browser` only works together with `LINKEDIN_ALLOW_BROWSER=1`. Automating the LinkedIn site can violate its terms and get your account restricted. The official API is the safe path.

How it works: the plugin opens its own Chrome profile (separate from yours) and you log in to LinkedIn in that window. The plugin never reads your password or cookies. Install the extra with `uv sync --project server --extra browser`, then run `python server/navegador.py login`.

- **Rehearsal:** `python server/navegador.py ensaio --texto "..."` types the post in the LinkedIn box and checks that the post is public and the Publish button is ready, but never clicks Publish.
- **Publishing:** text, link and image posts. The plugin clicks Publish once, after checking the page, the exact text, the attached image, the public visibility and a single enabled Publish button. If anything is unclear after the click, the post goes to `failed/` and is never repeated on its own; check LinkedIn before trying again.
- **Scheduling on LinkedIn:** `python server/fila.py agendar-linkedin <draft id> --sim` hands a post that is already in the local queue to LinkedIn's own scheduler (the clock next to Publish), using the date and time from the queue. LinkedIn then keeps the schedule and publishes at that time even if your computer is off; you can see and cancel it in LinkedIn, in the clock dialog under "Agendamento realizado (N)". The plugin types the date and time, and only continues when LinkedIn's own summary line shows exactly that date and time. The post leaves the local queue so it is not published twice. The time zone is the one of your computer.
- PDFs, polls and videos are not published by the browser backend yet.

## Install

```bash
git clone https://github.com/armandonettox/linkedin-plugin
cd linkedin-plugin
uv sync --project server
```

Create an app on LinkedIn Developers (product "Share on LinkedIn", scope `w_member_social`, redirect URL `http://127.0.0.1:8765/callback`), then log in through the browser. Either ask your agent to call `start_login`, or run:

```bash
python server/auth.py login
```

A browser tab opens, you sign in to LinkedIn and approve, and the token is stored locally. The agent never sees your password or the token.

In `two-step` mode, `confirm.py publish <id>` asks for the word `publicar` in the terminal, or in a local page (`127.0.0.1`) when there is no terminal. An agent with its own browser could click that page; for such agents use `direct`.

Register the server in your agent with `uv --directory <path>/server run main.py`. See [docs/agentes.md](docs/agentes.md).

## Install in OpenBot

OpenBot can install the plugin by itself. Send it this prompt:

```text
Install the linkedin-plugin MCP server in your own environment.
1. Clone https://github.com/armandonettox/linkedin-plugin into ~/linkedin-plugin. If the folder already exists, run git pull --ff-only there instead.
2. Read skills/instalar-no-openbot/SKILL.md in that folder and follow it step by step.
3. Keep the publishing mode on draft. Do not publish or schedule anything.
4. Never ask for my LinkedIn password: I will sign in myself in the browser window. Tell me whenever I have to do something.
```

The skill installs `uv`, the dependencies and Chromium in the agent's own folders (no root), registers the server over stdio and waits for you to sign in. The sign-in window opens on the agent display of OpenBot, so you need a way to see that screen; with no visible display the skill stops and says so. It uses the browser backend, with the risk described above.

## Scheduling

LinkedIn has no scheduling API, so the plugin keeps a local queue. Run `python server/fila.py run-due` every few minutes (Task Scheduler, cron or your agent loop): in `draft` mode nothing is published, in `two-step` due posts become confirmation requests, in `direct` they are published. Details in [docs/agendamento.md](docs/agendamento.md).

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `LINKEDIN_MODE` | `draft` | `draft`, `two-step` or `direct` |
| `LINKEDIN_BACKEND` | `api` | `api` or `browser` |
| `LINKEDIN_ALLOW_BROWSER` | unset | Must be `1` to allow the browser backend |
| `LINKEDIN_WEB_BASE_URL` | LinkedIn site | Points the browser backend at a fake LinkedIn site in tests |
| `LINKEDIN_BROWSER_CHANNEL` | `chrome` | Browser for the browser backend: `chrome`, `msedge` or `chromium` (the one Playwright downloads) |
| `LINKEDIN_API_BASE_URL` | LinkedIn API | Points the server at a fake LinkedIn in tests |
| `LINKEDIN_DATA_DIR` | `~/.linkedin-plugin` | Where drafts, queue and token live |
| `LINKEDIN_API_VERSION` | `202606` | LinkedIn API version header (`YYYYMM`) |
| `LINKEDIN_MEDIA_DIR` | `~/.linkedin-plugin/media` | The only folder images, PDFs and videos are accepted from |
| `LINKEDIN_CLIENT_ID` | unset | Client ID of your LinkedIn app (or `client.json` in the data folder) |
| `LINKEDIN_CLIENT_SECRET` | unset | Client secret of your LinkedIn app (or `client.json` in the data folder) |
| `LINKEDIN_AUTH_BASE_URL` | LinkedIn login site | Points the login at a fake LinkedIn in tests |
| `LINKEDIN_REDIRECT_PORT` | `8765` | Local port for the login return; must match the redirect URL of the app |
| `LINKEDIN_TRANSPORT` | `stdio` | `stdio` or `streamable-http` (MCP over HTTP, for an agent in another container) |
| `LINKEDIN_HTTP_HOST` | `127.0.0.1` | Address the HTTP transport listens on; outside 127.0.0.1 it needs `LINKEDIN_HTTP_ALLOWED_HOSTS` |
| `LINKEDIN_HTTP_PORT` | `8780` | Port of the HTTP transport |
| `LINKEDIN_LOGIN_VNC` | unset | Set to `1` on a server with no screen (the container image): `start_login` returns at once with a noVNC address and a temporary VNC password, and you sign in through an SSH tunnel |
| `LINKEDIN_LOGIN_VNC_PORT` | `6080` | Port of the noVNC page inside the container |
| `LINKEDIN_HTTP_ALLOWED_HOSTS` | unset | Comma-separated Host names (with port) the HTTP transport accepts; there is no login, so keep the port on a private network |

## Tests

```bash
uv run --project server --frozen python -m unittest discover -s tests -v
```

## License

MIT
