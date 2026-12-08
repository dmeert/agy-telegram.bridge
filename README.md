<div align="center">
  <img src="assets/logo.png" alt="agy-telegram.bridge logo" width="112" height="112" />
  <h1>agy-telegram.bridge</h1>
  <p>Control a headless Antigravity agent from Telegram.</p>
  <p>
    <a href="https://github.com/dmeert/agy-telegram.bridge/actions/workflows/ci.yml"><img src="https://github.com/dmeert/agy-telegram.bridge/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
    <img src="https://img.shields.io/badge/python-3.11%2B-4881f6" alt="Python 3.11+" />
    <img src="https://img.shields.io/badge/Telegram%20Bot%20API-10.0-61b8d2" alt="Telegram Bot API 10.0" />
    <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-60c17c" alt="Apache-2.0 License" /></a>
  </p>
  <p>
    <a href="#quick-start">Quick Start</a> ·
    <a href="#controls">Controls</a> ·
    <a href="#configuration">Configuration</a> ·
    <a href="#security">Security</a> ·
    <a href="docs/setup.md">Full Setup Guide</a> ·
    <a href="docs/architecture.md">Architecture</a>
  </p>
</div>

---

`agy-telegram.bridge` connects a private Telegram chat to a headless [Antigravity](https://antigravity.google) daemon (`agy remote-control serve`) running on your Linux host. Send prompts from your phone, follow tool execution in real time, answer interactive questions with inline buttons, and push one-way alerts from scripts or systemd timers.

```mermaid
flowchart LR
    Phone["Telegram Chat"] <-->|"Bot API 10.0"| Bridge["agy-telegram-bridge"]
    Bridge -->|"agentapi CLI"| Daemon["Antigravity Daemon"]
    Daemon -.->|"transcript.jsonl"| Bridge
    Jobs["Cron / systemd"] -->|"agy-telegram-notify"| Phone
```

## Overview

- **Dedicated project isolation.** Bot threads run inside their own Antigravity project and read the conversation index in read-only mode, keeping them separate from CLI and web sessions.
- **Real-time feedback.** Tool steps stream live as ephemeral draft previews while the agent works, and final replies convert GitHub-flavoured Markdown into Telegram HTML without breaking code fences across message splits.
- **Persistent button tray.** Common actions sit in a 2×3 keyboard docked under the input bar, alongside built-in Linux host telemetry (`CPU`, `RAM`, disk, temperature, uptime, and `systemd --user` services).
- **Minimal footprint.** Pure Python (`python-telegram-bot` is the only runtime dependency), no state or tokens written to disk, and automatic backoff across boot-time network outages.
- **Built-in discovery and notifications.** Run `/discover` for a read-only survey of local integrations, or call `agy-telegram-notify` from shell scripts and `systemd` jobs.

## Quick Start

Requires Linux with `systemd --user`, Python 3.11+, a running Antigravity CLI daemon (`~/.gemini/antigravity-cli/bin/agentapi`), a bot token from [@BotFather](https://t.me/BotFather), and your numeric Telegram user ID.

See [docs/setup.md](docs/setup.md) for the complete walkthrough (BotFather hardening, finding your user ID without third-party bots, `loginctl enable-linger`, and troubleshooting).

```bash
# 1. Install into an isolated virtual environment
git clone https://github.com/dmeert/agy-telegram.bridge.git
cd agy-telegram.bridge
python3 -m venv ~/.local/share/agy-telegram-bridge/venv
~/.local/share/agy-telegram-bridge/venv/bin/pip install .

# 2. Write credentials without storing the token in shell history
umask 077
install -d -m 700 ~/.config/agy-telegram-bridge
read -rsp "Bot token: " T; echo
read -rp  "Telegram user ID: " U
printf 'TELEGRAM_BOT_TOKEN=%s\nTELEGRAM_ALLOWED_USERS=%s\n' "$T" "$U" > ~/.config/agy-telegram-bridge/env
unset T U

# 3. Install and start the systemd user service
install -D -m 644 examples/agy-telegram-bridge.service ~/.config/systemd/user/agy-telegram-bridge.service
systemctl --user daemon-reload
systemctl --user enable --now agy-telegram-bridge.service
```

Open your bot in Telegram and send `/start` to pin the control keyboard.

## Controls

All keyboard actions are also available as slash commands (`/system`, `/session`, `/new`, `/discover`, `/approve`, `/hub`, `/hide`).

| Keyboard Button | Action |
| :--- | :--- |
| `🖥️ System` | Local CPU, RAM, disk, load, temperature, uptime, and user services |
| `💬 Session` | Daemon connection state, active thread details, and one-tap copy of the thread ID |
| `✨ New Thread` | Start a fresh conversation on your next message (or use `/new <prompt>`) |
| `🔎 Discover` | Run a read-only environment survey and get tailored integration proposals |
| `🔐 Approvals` | Send `Approve once`, `Always approve`, or `Deny` to an active turn |
| `🚀 Hub` | Open [Antigravity](https://antigravity.google) in your browser and view all commands |

Any plain text message prompts the agent directly. Sending another message while a turn is running forwards it into the active conversation.

## Notifications & Discovery

**One-way script alerts:** `agy-telegram-notify` reads credentials from the environment or `~/.config/agy-telegram-bridge/env` and messages every user in `TELEGRAM_ALLOWED_USERS`.

```bash
~/.local/share/agy-telegram-bridge/venv/bin/agy-telegram-notify "Backup completed"
echo "Disk usage at 91% on $(hostname)" | ~/.local/share/agy-telegram-bridge/venv/bin/agy-telegram-notify
```

Exit codes: `0` delivered, `1` delivery failed, `2` configuration error.

**Environment discovery:** Tap `🔎 Discover` (or send `/discover`) to start a fresh thread using [`discover_integrations.md`](src/agy_telegram_bridge/prompts/discover_integrations.md). The agent inspects local MCP servers, systemd units, containers, and CLI tools strictly read-only—without scanning your network, reading private content, or printing secrets—and proposes ranked ideas with tap-to-build buttons.

## Configuration

All settings are read from environment variables (see [`examples/env.example`](examples/env.example)).

| Variable | Default | Description |
| :--- | :--- | :--- |
| `TELEGRAM_BOT_TOKEN` | *required* | Bot token from BotFather |
| `TELEGRAM_ALLOWED_USERS` | *required* | Comma-separated numeric Telegram user IDs |
| `AGY_TRUST_MODE` | `restricted` | `restricted` (workspace only) or `full` (pre-approved, unsandboxed) |
| `AGY_WORKSPACE_DIR` | `~/.local/share/agy-telegram-bridge/workspace` | Working directory granted to the Telegram project |
| `AGY_HOME` | `~/.gemini/antigravity-cli` | Antigravity application data directory |
| `AGY_DAEMON_UNIT` | `antigravity-cli-daemon.service` | `systemd --user` unit running the daemon |
| `AGY_PROJECT_ID` / `AGY_PROJECT_NAME` | `telegram` / `Telegram` | Dedicated Antigravity project ID and display name |
| `AGY_TURN_TIMEOUT` | `3000` | Maximum seconds to stream a single turn |
| `AGY_LS_PORT`, `AGY_CSRF_TOKEN` | *auto* | Manual overrides for daemon endpoint discovery |
| `AGY_TELEGRAM_LOG_FILE` | *unset* | Optional rotating log file path (5 MB × 3); defaults to stdout/journal |

## Security

- **Deny by default.** Only numeric IDs listed in `TELEGRAM_ALLOWED_USERS` inside private chats are accepted; all other messages are dropped silently and logged with the sender's ID.
- **Explicit trust boundaries.** Default `restricted` mode relies on Antigravity's permission model. Setting `AGY_TRUST_MODE=full` grants unrestricted file, shell, and MCP access—anyone controlling your Telegram account or bot token controls the host.
- **Secret hygiene.** `TELEGRAM_BOT_TOKEN` is stripped from `agentapi` child environments and suppressed from HTTP logs; daemon CSRF tokens stay in memory and are never written to disk.

See [SECURITY.md](SECURITY.md) for vulnerability reporting and [docs/architecture.md](docs/architecture.md) for full technical details.

## Contributing & License

Contributions are welcome—see [CONTRIBUTING.md](CONTRIBUTING.md) for development setup and guidelines, and [CHANGELOG.md](CHANGELOG.md) for release history.

Licensed under the [Apache License 2.0](LICENSE).
