# Setup Guide

This guide walks through creating a Telegram bot, configuring credentials safely, running the bridge as a hardened `systemd --user` service, and troubleshooting common issues.

## 1. Check Prerequisites

Verify that your host meets the runtime requirements before installing:

```bash
python3 --version                                  # Python 3.11 or newer
systemctl --user --version | head -1               # systemd user manager active
ls ~/.gemini/antigravity-cli/bin/agentapi          # agentapi wrapper present
pgrep -af 'remote-control'                         # Antigravity daemon running
```

The final command should display the `agy … remote-control serve` process. If the daemon is not running yet, configure and start it first using the Antigravity CLI documentation.

Check the name of the user unit managing your daemon:

```bash
systemctl --user list-units | grep -i -e agy -e antigravity
```

The bridge defaults to `antigravity-cli-daemon.service`. If your unit has a different name, set `AGY_DAEMON_UNIT` in step 5 and update `After=` / `Wants=` in the installed service file.

## 2. Create a Telegram Bot

1. Open [@BotFather](https://t.me/BotFather) in Telegram (verify the blue check mark).
2. Send `/newbot`.
3. Provide a display name (for example, `My Agent`).
4. Provide a globally unique username ending in `bot` (for example, `my_agent_example_bot`).
5. Copy the **HTTP API token** (`123456789:AA…`). Treat it as a root password—never paste it into public chats, issues, or git repositories.
6. Harden the bot inside BotFather:
   - Run `/setjoingroups` → select your bot → **Disable** (prevents anyone from adding the bot to group chats).
   - Run `/setprivacy` → select your bot → **Enable** (ensures group privacy if groups are ever enabled later).
7. **Token rotation:** If a token is ever exposed, run `/revoke` in BotFather, update `~/.config/agy-telegram-bridge/env`, and restart the service.

## 3. Find Your Numeric Telegram User ID

Authorization uses numeric user IDs rather than `@usernames`, which can be renamed or reassigned. Choose either method:

- **Using a lookup bot:** Message [@userinfobot](https://t.me/userinfobot); it replies with your numeric `Id`.
- **Without third-party bots:** Complete steps 4–6 using `TELEGRAM_ALLOWED_USERS=1` as a placeholder, message your bot once, and read your ID from the rejection log (`Rejected update from user_id=<ID>`) via `systemctl --user status agy-telegram-bridge`. Update the env file with your real ID and restart the service.

## 4. Install the Package

```bash
git clone https://github.com/dmeert/agy-telegram.bridge.git
cd agy-telegram.bridge

python3 -m venv ~/.local/share/agy-telegram-bridge/venv
~/.local/share/agy-telegram-bridge/venv/bin/pip install .
```

## 5. Configure Environment Variables

Create the `0600` environment file interactively so your bot token stays out of shell history:

```bash
umask 077
install -d -m 700 ~/.config/agy-telegram-bridge

read -rsp "Bot token from BotFather: " T; echo
read -rp  "Your numeric Telegram user ID: " U
printf 'TELEGRAM_BOT_TOKEN=%s\nTELEGRAM_ALLOWED_USERS=%s\n' "$T" "$U" > ~/.config/agy-telegram-bridge/env
unset T U

ls -l ~/.config/agy-telegram-bridge/env      # expected: -rw-------
```

Refer to [`examples/env.example`](../examples/env.example) for optional settings (`AGY_TRUST_MODE`, `AGY_WORKSPACE_DIR`, `AGY_DAEMON_UNIT`, `AGY_TURN_TIMEOUT`, `AGY_TELEGRAM_LOG_FILE`).

> [!NOTE]
> `systemd` parses `EnvironmentFile` literally: put one `KEY=VALUE` pair per line and place comments on their own lines (trailing `# ...` comments become part of the value).

> [!IMPORTANT]
> **Choosing `AGY_TRUST_MODE`:** Start with the default `restricted` mode, which grants only the workspace directory and delegates approvals to Antigravity's permission policy. Setting `AGY_TRUST_MODE=full` pre-approves file access, shell commands, URLs, and MCP tools with sandboxing disabled—only enable it on hosts where your Telegram account (protected with 2FA) is treated as an administrator credential.

## 6. Enable the systemd Service

```bash
install -D -m 644 examples/agy-telegram-bridge.service ~/.config/systemd/user/agy-telegram-bridge.service
systemctl --user daemon-reload
systemctl --user enable --now agy-telegram-bridge.service

# Keep user services running after logout on headless servers
loginctl enable-linger "$USER"

systemctl --user status agy-telegram-bridge.service
```

Healthy startup logs include:

```text
Starting bridge (project=Telegram, trust=restricted, allowed users=1)
```

### Optional Foreground Test

To test without `systemd` first:

```bash
set -a; . ~/.config/agy-telegram-bridge/env; set +a
~/.local/share/agy-telegram-bridge/venv/bin/agy-telegram-bridge   # Ctrl-C to stop
```

## 7. Verify in Telegram

1. Open `t.me/<your_bot_username>` and tap **Start** (or send `/start`).
2. Confirm the status card shows 🟢 and the 2×3 control keyboard appears below the message input bar.
3. Tap **🖥️ System** to verify local host telemetry, then send a short prompt (for example, `What tools do you have configured?`) to verify live progress streaming and HTML formatting.
4. Tap **🔎 Discover** to run a read-only integration survey of your host.

## Upgrading & Uninstalling

**Upgrade:**

```bash
cd agy-telegram.bridge
git pull
~/.local/share/agy-telegram-bridge/venv/bin/pip install .
systemctl --user restart agy-telegram-bridge.service
```

**Uninstall:**

```bash
systemctl --user disable --now agy-telegram-bridge.service
rm -f ~/.config/systemd/user/agy-telegram-bridge.service
systemctl --user daemon-reload
rm -rf ~/.config/agy-telegram-bridge ~/.local/share/agy-telegram-bridge
```

Optionally send `/deletebot` to `@BotFather` if you no longer need the Telegram bot.

## Troubleshooting

| Symptom | Cause & Resolution |
| :--- | :--- |
| `configuration error: TELEGRAM_BOT_TOKEN is not set` or `TELEGRAM_ALLOWED_USERS is empty` | The env file is missing, unreadable, or lacks required keys. Verify path and `0600` permissions from step 5. |
| Bot ignores all messages | Your numeric ID is not in `TELEGRAM_ALLOWED_USERS`, or you are messaging from a group chat. Check logs for `Rejected update from user_id=…`. |
| `Conflict: terminated by other getUpdates request` | Another instance is polling Telegram with the same bot token. Stop the duplicate process or create a dedicated bot token per host. |
| 🔴 `daemon unreachable` | The Antigravity daemon is stopped or uses a different unit name (`AGY_DAEMON_UNIT`). For non-systemd daemons, set `AGY_LS_PORT` and `AGY_CSRF_TOKEN`. |
| `Dispatch failed … agentapi … not found` | An Antigravity self-update replaced the running binary and left the `agentapi` wrapper pointing at a deleted path. Restart the Antigravity daemon so it regenerates the wrapper. |
| Replies arrive, but tool calls wait indefinitely | In `restricted` mode, Antigravity may wait for interactive approval in its UI. Grant the needed rules in Antigravity or explicitly switch to `AGY_TRUST_MODE=full`. |
| `Transient Telegram network error: Bad Gateway` | Temporary Telegram API or ISP drop. The bridge backs off and reconnects automatically, including during boot. |
| Empty output from `journalctl --user` | User journal persistence is disabled on your distribution. Inspect recent output with `systemctl --user status agy-telegram-bridge`, or configure `AGY_TELEGRAM_LOG_FILE`. |
