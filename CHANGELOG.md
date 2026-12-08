# Changelog

All notable changes to `agy-telegram.bridge` are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] - 2026-12-08

### Added
- Persistent 2×3 `ReplyKeyboardMarkup` control tray (`🖥️ System`, `💬 Session`, `✨ New Thread`, `🔎 Discover`, `🔐 Approvals`, `🚀 Hub`) alongside `/hide` and `/hub`.
- `system.py` zero-dependency Linux host telemetry module (CPU, RAM, disk, load, temperature, uptime, and `systemd --user` services rendered in `<blockquote expandable>`).
- Telegram Bot API 10.0 UI support: semantic inline button styles (`PRIMARY`, `SUCCESS`, `DANGER`), one-tap `CopyTextButton` for thread IDs, language-tagged fenced code blocks, and live ephemeral `send_message_draft` progress updates.
- Project branding (`assets/logo.png`, `assets/social-preview.png`) and structured documentation (`docs/setup.md`, `docs/architecture.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, GitHub issue/PR templates).

### Changed
- Cleared the Telegram bot command dropdown on startup (`delete_my_commands`, `MenuButtonDefault`) in favor of the persistent keyboard tray while retaining slash-command handlers.
- Required `python-telegram-bot>=22.7,<23` for Bot API 10.0 draft streaming and styled buttons.
- Enabled `run_polling(bootstrap_retries=-1)` so boot-time network outages back off cleanly instead of crashing the service.
- Added `post_shutdown` background task cancellation to avoid pending-task warnings on exit.

## [0.1.0] - 2026-11-09

### Added
- Initial Apache-2.0 release of `agy-telegram-bridge` and `agy-telegram-notify`.
- Deny-by-default private-chat authorization via `TELEGRAM_ALLOWED_USERS`.
- Isolated Antigravity project provisioning (`AGY_TRUST_MODE=restricted` default) and read-only SQLite conversation index lookup.
- In-memory daemon port and `--csrf_token` discovery with subprocess secret scrubbing.
- Incremental byte-offset transcript tailing, GFM → Telegram HTML rendering, fence-safe chunk splitting, and explicit agent button directives.
- Bundled read-only `/discover` integration survey prompt and hardened `systemd --user` example unit.
