# CLAUDE.md

Guidance for AI assistants (Claude Code) working in this repository.

## What this is

Ottobot is a chatbot for Ottawa's MeshCore mesh radio network. It connects
to a MeshCore companion device (serial/BLE/TCP), listens for channel
messages, and responds to `!`-prefixed commands when addressed by name.
Commands are community-contributed, one file each, auto-discovered — there is no
central registry to edit.

## Requirements & setup

- Python 3.13+ (see `.python-version`)
- Dependency/task runner: [`uv`](https://docs.astral.sh/uv/)

> **Note for cloud container environments (e.g. Claude Code on the web):**
> `uv` normally auto-downloads the pinned Python, but in a sandboxed cloud
> container Python 3.14 will *not* auto-download (no network access to the
> Python build server). Use the pre-installed 3.13 instead — e.g.
> `uv sync --python 3.13` / `uv run --python 3.13 ...`. You can tell you're
> in such an environment by signs like an `HTTPS_PROXY` being set, the repo
> living under `/home/user/`, or `uv python install 3.14` failing to fetch;
> when in doubt, check whether `python3.14` is already on `PATH` before
> relying on an auto-download.

```bash
uv sync               # install deps (including dev group)
uv run black .        # auto-format the code (black)
uv run pytest         # run the test suite
uv run pytest --cov   # ...with branch coverage (CI fails under 95%)
uv run ty check       # type check (ty, not mypy)
```

Always run `uv run black --check .`, `uv run pytest --cov`, and
`uv run ty check` before considering a change done — CI runs exactly these
three steps (`.github/workflows/ci.yml`). Run `uv run black .` to fix any
formatting the check flags.

## Architecture

The core bot logic (`bot.py`, `context.py`, `registry.py`, `discovery.py`)
is transport-agnostic and knows nothing about meshcore/radios. `runner.py`
is the only module that talks to the real `meshcore` library;
`simulator.py` provides an in-memory REPL for trying commands without a
device. `registry.py` holds the `@command`/`@sink`/`@task`/`@on_start`
markers and `discovery.py` the shared module auto-discovery. Commands
live one-per-file in `src/ottobot/commands/`, auto-discovered by
`load_commands()`. Sinks (handlers that see every message) live in
`src/ottobot/sinks/`, loaded by `load_sinks()`. Scheduled tasks (handlers
the runner calls on a timer instead of in response to a message) live in
`src/ottobot/tasks/`, loaded by `load_tasks()`. `cli.py` wires it all
together as the `ottobot` entry point. `telemetry.py` sets up OpenTelemetry
tracing to Honeycomb; it is inert unless a Honeycomb key is configured, so
handlers can record spans unconditionally.

## Key conventions

- **Adding a command**: create `src/ottobot/commands/<name>.py` with a
  top-level `@command("name", help="...", aliases=(...))` async handler
  taking `ctx: Context` and returning `str | None`. Add a matching
  `tests/test_command_<name>.py` (copy `test_command_ping.py` for shape —
  it registers just that module against a fresh `Ottobot(name=...)` and dispatches
  test messages via `tests/helpers.py`'s `addressed()`/`channel_msg()`/
  `ReplyRecorder`). Try it interactively with `uv run ottobot --simulate`.
- **Adding a scheduled task**: create `src/ottobot/tasks/<name>.py` with a
  top-level `@task("name", interval=timedelta(...), channel=OTT_ALERTS,
  help="...")` async handler taking `ctx: TaskContext` (no incoming
  message — there isn't one) and returning `str | None`. `channel` is one of
  the channel constants from `src/ottobot/channels.py` (`PUBLIC`, `OTT_ALERTS`,
  …), referenced directly rather than by name. The runner calls it
  immediately on startup, then every `interval`. To run at fixed clock
  times instead, pass `at=(time(9, tzinfo=ZoneInfo("America/Toronto")), ...)`
  in place of `interval` — such a task runs daily at each time and never on
  startup (see `src/ottobot/tasks/welcome.py`). Whatever it returns or
  sends via `ctx.reply(...)` is broadcast on that `channel` (output is
  dropped with an error if the bot hasn't joined it). Try it interactively
  with `uv run ottobot --simulate` and `/task <name>`. See
  `src/ottobot/tasks/weather_alerts.py` for an example.
- **Handler state goes in `state=`, not module globals**: a command or task
  that remembers things between calls declares a dataclass and passes it as
  `@command(..., state=MyState)` / `@task(..., state=MyState)`. Each bot
  builds one instance when it registers the handler and passes it as
  `ctx.state` on every call — mutate it in place. Annotate the argument as
  `ctx: Context[MyState]` / `ctx: TaskContext[MyState]` so `ty` checks the
  fields (it flags a handler whose annotation doesn't match its `state=`).
  State is in memory only and resets on restart. In tests, build the
  context with `state=MyState()` directly, or read it back from the bot via
  `bot.command_state(name)` / `bot.task_state(name)`; there's nothing to
  monkeypatch. See `src/ottobot/tasks/weather_alerts.py`.
- **Module docstrings double as help text/usage** — e.g.
  `"""!ping — check that the bot is alive..."""`. Follow this style for new
  commands.
- **Commands only answer on the command channels** — `COMMAND_CHANNELS` in
  `src/ottobot/channels.py` (`#bots`, `#testing`, `#ottobot-testing`).
  Command messages on any other joined channel (public, `#ott-alerts`) are
  silently ignored by dispatch. Sinks still see every message on every
  joined channel, and scheduled tasks broadcast on their declared channel
  regardless. The simulator starts on `#bots` so commands answer out of
  the box.
- **Don't trust `ctx.sender_name`** — every message is a channel message,
  and the name is recovered from a spoofable `"Name: message"` text
  convention, so never use it for authorization.
- **Handlers must not block** — they run in the bot's single event loop. No
  blocking I/O or long computation; use `asyncio`-friendly APIs.
- **Keep replies short** — mesh bandwidth is limited; aim for a single
  packet (`MAX_MESSAGE_LEN`, 140 UTF-8 bytes, in `src/ottobot/messages.py`).
  If output can run longer (a listing, say), split it with
  `pack_messages(...)` from the same module and send the pieces with
  `ctx.reply_many(...)` (see `src/ottobot/commands/channels.py`); use
  `fits(...)` to check a single string.
- **Command/alias names must be unique** — duplicates raise `ValueError` at
  registration time (caught by CI via `load_commands()` at bot construction
  / tests).
- Returning `None` from a handler sends no reply; returning a `str` sends
  it; call `await ctx.reply(...)` directly for multiple replies.

## Debugging on the mesh

`DEBUGGING.md` covers investigating dropped or missing replies with
Honeycomb (what the bot did) and the Beacon packet analyzer API at
analyzer.meshmapper.net (what the rest of the mesh heard), joined by the
packet hash.

## Testing notes

Tests run against a fake in-memory bot/device — no hardware needed.
`tests/conftest.py` provides `bot`/`reply` fixtures; `tests/helpers.py`
provides `channel_msg()`, `addressed()` (a channel message that mentions
the bot and arrives on `#bots` so commands run), and `ReplyRecorder`.
`pytest-asyncio` is in `auto` mode, so async tests need no extra
decorators.

Handlers that make HTTP requests are tested with
[respx](https://lundberg.github.io/respx/) via the `api` fixture in
`tests/conftest.py`, which mocks at the transport layer so the real
`httpx.AsyncClient` runs — don't replace the client with a fake. Cover non-200
responses, timeouts and malformed JSON as well as the happy path (see
`tests/test_task_weather_alerts.py`).

`tests/test_live_apis.py` checks the real upstream APIs still have the shape
the tasks parse. It's marked `live` and deselected by default; run it with
`uv run pytest -m live`. `.github/workflows/live-apis.yml` runs it weekly and
opens or updates an issue on failure, separately from CI so a flaky upstream
never blocks a merge.

Property-based tests use [hypothesis](https://hypothesis.readthedocs.io/)
and live in `tests/test_properties.py` — prefer them for logic that takes
free text off the mesh (parsing, addressing, reply formatting). Build the
bot inside the test rather than via the `bot` fixture, since a
function-scoped fixture is shared across every generated example. CI runs
with `HYPOTHESIS_PROFILE=ci` (registered in `tests/conftest.py`), which
disables the per-example deadline.
