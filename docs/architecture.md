# Architecture

`agy-telegram.bridge` is a single-process asynchronous Python service built on `python-telegram-bot` (Telegram Bot API 10.0). It acts as a thin, stateless transport between a private Telegram chat and a local Antigravity CLI daemon.

## Turn Lifecycle

```mermaid
sequenceDiagram
    participant U as Telegram User
    participant B as agy-telegram-bridge
    participant A as agentapi CLI
    participant D as Antigravity Daemon
    participant T as transcript.jsonl

    U->>B: Text message or button tap
    B->>B: Verify user_id + private chat
    B->>A: new-conversation / send-message (in worker thread)
    A->>D: Localhost RPC (with in-memory CSRF token)
    loop Every 1.5s until PLANNER_RESPONSE
        B->>T: Read appended complete JSONL lines by byte offset
        B-->>U: Ephemeral draft progress (send_message_draft)
        opt ask_question tool call
            B-->>U: Interactive inline buttons
        end
    end
    B-->>U: Final reply (GFM → Telegram HTML, fence-safe chunks)
```

## Module Layout

| Module | Responsibility |
| :--- | :--- |
| `config.py` | Environment variable parsing (`Settings.from_env`) with strict validation and deny-by-default allowlisting. |
| `daemon.py` | Thread-safe `DaemonClient` that discovers the running language-server loopback port and CSRF token in memory. |
| `agent.py` | Wraps `agentapi` invocations, maintains the isolated project definition, queries `conversation_summaries.db` read-only, and tails `transcript.jsonl` incrementally by byte offset. |
| `formatting.py` | Converts GitHub-flavoured Markdown to Telegram HTML, preserves code fences across chunk boundaries, parses explicit button directives, and formats Unicode gauges / expandable blockquotes. |
| `system.py` | Pure-stdlib Linux telemetry (`/proc/stat`, `/proc/meminfo`, `/proc/uptime`, `/sys/class/thermal`, `os.statvfs`, `systemctl --user --output=json`). |
| `bot.py` | Telegram handlers, persistent 2×3 control keyboard, single-watcher-per-conversation streaming, ephemeral draft updates, and lifecycle hooks (`post_init`, `post_shutdown`). |
| `notify.py` | Standalone `agy-telegram-notify` CLI for pushing one-way notifications from cron jobs, shell scripts, and `systemd` `OnFailure=` hooks. |
| `prompts.py` | Loads bundled read-only prompts (such as `prompts/discover_integrations.md`) via `importlib.resources`. |

## Key Design Decisions

### Project & Database Isolation
Every Telegram conversation is scoped to a dedicated Antigravity project (`AGY_PROJECT_ID`, default `telegram`). The bridge opens `~/.gemini/antigravity-cli/conversation_summaries.db` in read-only URI mode (`?mode=ro`) and filters strictly by `project_id = ? AND parent_conversation_id = '' AND killed = 0`, preventing bot messages from mixing with CLI or web conversations.

### In-Memory Daemon Discovery
Rather than persisting credentials to disk, `DaemonClient` resolves the daemon PID via `systemctl --user show -p MainPID` (or `pgrep -u <uid>`), locates its listening loopback port (`--hub-port` or `ss -tlpnH`), verifies the HTTP endpoint, and reads `--csrf_token=` from `/proc/<pid>/cmdline`. Both values remain in memory only, and `TELEGRAM_BOT_TOKEN` / `TELEGRAM_ALLOWED_USERS` are stripped before spawning `agentapi`.

### Non-Blocking Execution & Streaming
- `concurrent_updates(True)` ensures button taps (such as `ask_question` responses or `🖥️ System`) remain responsive while an agent turn runs.
- Blocking subprocess, SQLite, and loopback HTTP calls execute via `asyncio.to_thread()`.
- Transcript files are tailed from the last committed byte offset rather than re-read from byte 0; partially flushed trailing lines are deferred to the next poll tick.
- A single `Watch` tracks each active conversation so follow-up messages delivered mid-turn do not spawn duplicate stream pollers.

### Agent Button Protocol
The bridge never guesses buttons from prose. An agent reply can opt into inline buttons using either explicit directive (stripped from the visible message before sending):

```html
<!-- BUTTONS: ["Confirm", {"text": "Later", "data": "Remind me tomorrow"}] -->
```

```text
[BUTTON: Deploy staging | deploy to staging]
```

Button payloads are stored in a bounded in-memory `OrderedDict` (`s:<seq>`) so arbitrary UTF-8 strings never hit Telegram's 64-byte `callback_data` limit.

### Trust Modes
- **`restricted` (default):** Provisions only `folderUri` (`AGY_WORKSPACE_DIR`), delegating tool approval to Antigravity's own policy.
- **`full`:** Explicitly writes permissive `allow` rules and disables sandboxing in the dedicated project file. Enable only when the host and Telegram account security posture match full shell access.
