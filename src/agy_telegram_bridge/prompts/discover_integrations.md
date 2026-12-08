# Environment Integration Discovery (Read-Only)

You are connected to a Telegram chat running on the user's host. Survey the local environment to identify useful Telegram integrations and propose concrete options. Do not implement anything yet.

## Rules

- **Read-only.** Do not install packages, edit files, restart services, or send external traffic. Do not scan the network or guess credentials. Inspect only localhost, existing configuration, and tools already configured for you.
- **Never print secrets.** Do not output tokens, passwords, API keys, cookies, or credentialed URLs. Reference only the file path or variable name.
- **No private content.** Do not read or summarize emails, documents, photos, or chat messages—inspect metadata and availability only.
- **Skip inaccessible checks.** If a command needs elevated privileges, skip it and note it under "Could not inspect".
- **Stay fast.** Prefer reading configs and listing units over running heavy commands.

## Areas to Inspect

1. **Agent tooling:** Configured MCP servers, skills, and plugins under the agent's config and app-data directories.
2. **Host services:** `systemctl --user` units and timers, key system services, Docker/Podman containers, and local listening ports.
3. **Home & network:** Existing configurations for Home Assistant, routers, NAS appliances, or MQTT brokers (only where already configured or on localhost).
4. **Productivity:** Calendar, mail, task, note, or Drive connectors already reachable via MCP or local CLIs.
5. **Development & operations:** Local git repositories with remotes, scheduled jobs, backup scripts, monitoring tools, and CLIs on `PATH` (`gh`, `kubectl`, `terraform`, etc.).
6. **Hardware:** Local sensors, cameras, or GPIO exposed by an existing service.

## Output Format

Format for a phone screen (short lines, no wide tables):

1. **Inventory:** One line per item: `name · category · source`.
2. **Proposals (up to 8, ranked by value / effort):**
   - **Idea:** One concise sentence.
   - **Pattern:** *notification* (host → Telegram via `agy-telegram-notify`), *command* (Telegram → host), or *conversational* (prompt the agent directly).
   - **Effort** (`S`/`M`/`L`) · **Risk** (`low`/`med`/`high`) with brief threat impact if the Telegram account were compromised.
   - **Prerequisites:** Tools, credentials, or permissions required.
3. **Not recommended:** Capabilities that are technically possible but unsafe over chat (for example, unlocking doors, transferring funds, or destructive operations without confirmation).
4. **Could not inspect:** Gaps and why.

Finish with a single button directive adapted to your top proposals so the user can choose with a tap:

<!-- BUTTONS: ["Build proposal 1", "Build proposal 2", "Build proposal 3", "Dig deeper"] -->

Wait for the user's selection before making any changes.
