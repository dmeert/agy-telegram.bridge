# Security Policy

Because `agy-telegram.bridge` relays instructions to an agent that can execute tools on your host, security vulnerabilities are treated with high priority.

## Supported Versions

| Version | Supported |
| :--- | :--- |
| Latest `main` (`0.2.x`) | Yes |
| Older releases | No |

## Reporting a Vulnerability

**Do not open a public GitHub issue for security bugs.**

Report vulnerabilities privately through GitHub's [Private Vulnerability Reporting](../../security/advisories/new) page on this repository. Include reproduction steps, affected files, and the impact if known.

### In Scope
- Authorization bypasses (messages or callbacks from non-allowlisted users or group chats reaching the agent).
- Exposure of `TELEGRAM_BOT_TOKEN`, `ANTIGRAVITY_CSRF_TOKEN`, or host credentials in logs, replies, or child process environments.
- Unintended privilege escalation or project isolation breaks.

See the [Security](README.md#security) section of the README and [docs/architecture.md](docs/architecture.md) for the intended security model.
