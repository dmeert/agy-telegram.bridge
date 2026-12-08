"""Telegram front-end: Bot API 10.0 persistent dock, HTML cards, and live draft streaming."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from dataclasses import dataclass, field
import html
import json
import logging
from logging.handlers import RotatingFileHandler
import sys
from typing import Any, Dict, List, Optional

from telegram import (
    CopyTextButton,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    MenuButtonDefault,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    Update,
)
from telegram.constants import KeyboardButtonStyle
from telegram.error import NetworkError, TimedOut
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from . import formatting as fmt
from . import prompts
from . import system as sysinfo
from .agent import Agent, read_new_steps
from .config import ConfigError, Settings
from .daemon import DaemonClient

log = logging.getLogger("agy_telegram_bridge")

POLL_INTERVAL = 1.5       # transcript poll period (s)
TYPING_INTERVAL = 4.0     # Telegram "typing…" lasts ~5 s
DRAFT_REFRESH = 10.0      # Bot API ephemeral draft expires after 30 s
PILL_INTERVAL = 3.0       # min seconds between progress updates
PAYLOAD_CACHE = 512       # remembered button payloads (callback_data is capped at 64 bytes)

STYLE_PRIMARY = KeyboardButtonStyle.PRIMARY
STYLE_SUCCESS = KeyboardButtonStyle.SUCCESS
STYLE_DANGER = KeyboardButtonStyle.DANGER

# Persistent 2x3 docked control tray (routed before free-text chat)
BTN_SYSTEM = "🖥️ System"
BTN_SESSION = "💬 Session"
BTN_NEW = "✨ New Thread"
BTN_DISCOVER = "🔎 Discover"
BTN_APPROVE = "🔐 Approvals"
BTN_HUB = "🚀 Hub"

DOCK_LAYOUT: List[List[str]] = [
    [BTN_SYSTEM, BTN_SESSION],
    [BTN_NEW, BTN_DISCOVER],
    [BTN_APPROVE, BTN_HUB],
]

MAIN_KEYBOARD = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(label) for label in row] for row in DOCK_LAYOUT],
    resize_keyboard=True,
    is_persistent=True,
    input_field_placeholder="Ask Antigravity or tap a control…",
)


def _ibtn(
    text: str,
    *,
    callback_data: Optional[str] = None,
    url: Optional[str] = None,
    copy_text: Optional[str] = None,
    style: Optional[str] = None,
) -> InlineKeyboardButton:
    kwargs: Dict[str, Any] = {}
    if callback_data is not None:
        kwargs["callback_data"] = callback_data
    elif url is not None:
        kwargs["url"] = url
    elif copy_text is not None:
        kwargs["copy_text"] = CopyTextButton(text=copy_text)
    if style is not None:
        kwargs["style"] = style
    return InlineKeyboardButton(text, **kwargs)


@dataclass
class Watch:
    """One live transcript follower per conversation."""

    expected_finals: int = 1


@dataclass
class App:
    settings: Settings
    agent: Agent
    daemon: DaemonClient
    host: str = ""
    board: str = ""
    fresh_next: bool = False  # /new was issued: next message starts a new conversation
    watches: Dict[str, Watch] = field(default_factory=dict)
    payloads: "OrderedDict[str, str]" = field(default_factory=OrderedDict)
    bg_tasks: set = field(default_factory=set)
    _seq: int = 0
    _draft_seq: int = 0

    def __post_init__(self) -> None:
        if not self.host:
            self.host, self.board = sysinfo.detect_host()

    def remember(self, text: str) -> str:
        self._seq += 1
        key = f"s:{self._seq}"
        self.payloads[key] = text
        while len(self.payloads) > PAYLOAD_CACHE:
            self.payloads.popitem(last=False)
        return key

    def next_draft_id(self) -> int:
        self._draft_seq = (self._draft_seq % 2_000_000_000) + 1
        return self._draft_seq

    def spawn(self, coro) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self.bg_tasks.add(task)
        task.add_done_callback(self.bg_tasks.discard)
        return task

    async def cancel_tasks(self) -> None:
        tasks = list(self.bg_tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


def _app(context: ContextTypes.DEFAULT_TYPE) -> App:
    return context.application.bot_data["app"]


def _keyboard(app: App, rows: fmt.ButtonRows) -> Optional[InlineKeyboardMarkup]:
    if not rows:
        return None
    return InlineKeyboardMarkup(
        [[_ibtn(label[:64], callback_data=app.remember(text)) for label, text in row] for row in rows]
    )


# --------------------------------------------------------------------------- auth


async def _authorized(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Deny by default and stay silent toward strangers; the rejected ID is logged for the owner."""
    user, chat = update.effective_user, update.effective_chat
    if user and user.id in _app(context).settings.allowed_users and chat and chat.type == "private":
        return True
    log.warning("Rejected update from user_id=%s chat_type=%s", user.id if user else None, chat.type if chat else None)
    if update.callback_query:
        await update.callback_query.answer()
    return False


# --------------------------------------------------------------------------- sending


async def send_reply(target: Message, text: str, markup: Optional[InlineKeyboardMarkup] = None) -> None:
    chunks = fmt.split_chunks(text or "(empty response)")
    for i, chunk in enumerate(chunks):
        last = i == len(chunks) - 1
        body = fmt.gfm_to_html(chunk)
        try:
            if len(body) > fmt.TELEGRAM_LIMIT:
                raise ValueError("rendered chunk too long")
            await target.reply_text(
                body, parse_mode="HTML", reply_markup=markup if last else None, disable_web_page_preview=True
            )
        except Exception:
            try:
                await target.reply_text(chunk[: fmt.TELEGRAM_LIMIT], reply_markup=markup if last else None)
            except Exception as e:  # pragma: no cover - network failure
                log.error("Could not deliver reply: %s", e)


async def _card(update: Update, text: str, rows: Optional[List[List[InlineKeyboardButton]]] = None) -> None:
    """Send an HTML status card, editing in place when triggered from an inline button."""
    markup = InlineKeyboardMarkup(rows) if rows else None
    query = update.callback_query
    if query and query.message:
        try:
            await query.edit_message_text(
                text, reply_markup=markup, parse_mode="HTML", disable_web_page_preview=True
            )
            return
        except Exception as e:
            if "not modified" in str(e).lower():
                return
    target = query.message if query and query.message else update.message
    if target:
        await target.reply_text(text, reply_markup=markup, parse_mode="HTML", disable_web_page_preview=True)


# --------------------------------------------------------------------------- commands & views


def _esc(value: Any) -> str:
    return html.escape(str(value))


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _authorized(update, context):
        return
    app = _app(context)
    target = update.callback_query.message if update.callback_query else update.message
    if not target:
        return
    port, ok = await asyncio.to_thread(app.daemon.status)
    conv = await asyncio.to_thread(app.agent.active_conversation)
    text = (
        f"{'🟢' if ok else '🔴'} <b>Antigravity</b> · <code>{_esc(app.host)}</code>\n"
        f"<i>{_esc(app.board)}</i>\n\n"
        f"• <b>Project:</b> <code>{_esc(app.settings.project_name)}</code> (trust: <code>{_esc(app.settings.trust_mode)}</code>)\n"
        f"• <b>Session:</b> <code>{_esc(conv[:8] + '…') if conv else 'auto-create'}</code>\n\n"
        "<i>Use the buttons below, or send any message to prompt the agent.</i>"
    )
    await target.reply_text(text, reply_markup=MAIN_KEYBOARD, parse_mode="HTML")


async def hide_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _authorized(update, context) or not update.message:
        return
    await update.message.reply_text(
        "⌨️ Keyboard hidden. Send /start to bring it back.",
        reply_markup=ReplyKeyboardRemove(),
    )


def _build_system_card(app: App) -> str:
    m = sysinfo.read_host_metrics()
    svcs, failed = sysinfo.read_user_services()
    temp = f" · <code>{m['temp_c']:.1f}°C</code>" if m["temp_c"] is not None else ""
    body = (
        f"🖥️ <b>System</b> · <code>{_esc(app.host)}</code>\n"
        f"<i>{_esc(app.board)}</i>\n\n"
        f"• CPU  <code>{fmt.progress_bar(m['cpu_pct'])}</code>{temp}\n"
        f"• RAM  <code>{fmt.progress_bar(m['mem_pct'])}</code> (<code>{m['mem_used_gb']:.1f}/{m['mem_total_gb']:.0f}G</code>)\n"
        f"• Disk <code>{fmt.progress_bar(m['disk_pct'])}</code> (<code>{m['disk_free_gb']:.0f}G free</code>)\n"
        f"• Load <code>{m['load_1m']:.2f} / {m['load_5m']:.2f}</code> · Up <code>{fmt.fmt_age(m['uptime_sec'])}</code>"
    )
    if svcs or failed:
        lines = [
            f"{'🟢' if s['active'] == 'active' else '🔴'} <code>{_esc(s['unit'].removesuffix('.service'))}</code> ({_esc(s['sub'])})"
            for s in svcs
        ]
        if failed:
            lines.append(f"\n🚨 <b>Failed:</b> <code>{_esc(', '.join(failed))}</code>")
        title = f"User Services ({len(svcs)} active" + (f", {len(failed)} failed)" if failed else ")")
        body += "\n\n" + fmt.expandable(title, "\n".join(lines))
    return body


async def system_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _authorized(update, context):
        return
    app = _app(context)
    target = update.callback_query.message if update.callback_query else update.message
    if not update.callback_query and target:
        await _typing(target)
    text = await asyncio.to_thread(_build_system_card, app)
    rows = [[
        _ibtn("↻ Refresh", callback_data="cmd:system", style=STYLE_PRIMARY),
        _ibtn("💬 Session", callback_data="cmd:session"),
    ]]
    await _card(update, text, rows)


async def session_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _authorized(update, context):
        return
    app = _app(context)
    port, ok = await asyncio.to_thread(app.daemon.status)
    conv = await asyncio.to_thread(app.agent.active_conversation)
    title = await asyncio.to_thread(app.agent.conversation_title, conv) if conv else ""
    lines = [
        f"💬 <b>Session</b> · <code>{_esc(app.host)}</code>\n",
        f"• <b>Daemon:</b> {'🟢 online' if ok else '🔴 unreachable'}" + (f" (<code>localhost:{port}</code>)" if port else ""),
        f"• <b>Project:</b> <code>{_esc(app.settings.project_name)}</code> (trust: <code>{_esc(app.settings.trust_mode)}</code>)",
    ]
    if title:
        lines.append(f"• <b>Title:</b> <code>{_esc(title)}</code>")
    lines.append(f"• <b>ID:</b> <code>{_esc(conv)}</code>" if conv else "• <b>ID:</b> <i>none (created on next message)</i>")
    rows = [
        [
            _ibtn("＋ New thread", callback_data="cmd:new", style=STYLE_PRIMARY),
            _ibtn("↻ Refresh", callback_data="cmd:session"),
        ],
    ]
    if conv:
        rows.append([_ibtn("📋 Copy Thread ID", copy_text=conv)])
    await _card(update, "\n".join(lines), rows)


async def approve_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _authorized(update, context):
        return
    app = _app(context)
    rows = [
        [
            _ibtn("✓ Approve Once", callback_data=app.remember("Approve once"), style=STYLE_SUCCESS),
            _ibtn("✓ Always", callback_data=app.remember("Always approve"), style=STYLE_SUCCESS),
        ],
        [
            _ibtn("✕ Deny", callback_data=app.remember("Deny"), style=STYLE_DANGER),
            _ibtn("💬 Session", callback_data="cmd:session"),
        ],
    ]
    text = "🔐 <b>Quick Approvals</b>\n<i>Forward an approval decision to the active agent turn:</i>"
    await _card(update, text, rows)


async def hub_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _authorized(update, context):
        return
    cmds = (
        "• <code>/start</code> — pin the control keyboard\n"
        "• <code>/system</code> — host CPU, RAM, disk &amp; user services\n"
        "• <code>/session</code> — active thread &amp; daemon status\n"
        "• <code>/new [prompt]</code> — start a fresh conversation\n"
        "• <code>/discover</code> — read-only environment integration survey\n"
        "• <code>/approve</code> — quick Approve / Deny actions\n"
        "• <code>/hide</code> — hide the control keyboard"
    )
    text = (
        "🚀 <b>Antigravity Hub</b>\n\n"
        "<i>Open Antigravity in your browser, or expand the command list below.</i>\n\n"
        + fmt.expandable("Commands", cmds)
    )
    rows = [
        [_ibtn("🚀 Open Antigravity", url="https://antigravity.google", style=STYLE_PRIMARY)],
        [_ibtn("🔎 Discover Integrations", callback_data="cmd:discover")],
    ]
    await _card(update, text, rows)


async def new_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _authorized(update, context):
        return
    app = _app(context)
    target = update.callback_query.message if update.callback_query else update.message
    if not target:
        return
    prompt = " ".join(context.args or [])
    if not prompt:
        app.fresh_next = True
        await target.reply_text("✨ Next message starts a new thread.")
        return
    await run_turn(app, target, prompt, force_new=True)


async def _start_discovery(app: App, target: Message) -> None:
    await target.reply_text(
        "🔎 <b>Starting a read-only environment survey.</b> This takes a minute or two; "
        "the agent will propose integrations and wait for your choice.",
        parse_mode="HTML",
    )
    await run_turn(app, target, prompts.discover_integrations(), force_new=True)


async def discover_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _authorized(update, context) or not update.message:
        return
    await _start_discovery(_app(context), update.message)


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _authorized(update, context) or not update.message or not update.message.text:
        return
    text = update.message.text.strip()
    if text == BTN_SYSTEM:
        await system_command(update, context)
        return
    if text == BTN_SESSION:
        await session_command(update, context)
        return
    if text == BTN_NEW:
        _app(context).fresh_next = True
        await update.message.reply_text("✨ Next message starts a new thread.")
        return
    if text == BTN_DISCOVER:
        await _start_discovery(_app(context), update.message)
        return
    if text == BTN_APPROVE:
        await approve_command(update, context)
        return
    if text == BTN_HUB:
        await hub_command(update, context)
        return
    await run_turn(_app(context), update.message, text)


async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not await _authorized(update, context):
        return
    await query.answer()
    app, data = _app(context), query.data or ""
    if data == "cmd:system":
        await system_command(update, context)
    elif data == "cmd:session":
        await session_command(update, context)
    elif data == "cmd:start":
        await start_command(update, context)
    elif data == "cmd:discover":
        await _start_discovery(app, query.message)
    elif data == "cmd:approve":
        await approve_command(update, context)
    elif data == "cmd:hub":
        await hub_command(update, context)
    elif data == "cmd:new":
        app.fresh_next = True
        await query.message.reply_text("✨ Next message starts a new thread.")
    elif data.startswith("s:"):
        text = app.payloads.get(data)
        if text is None:
            await query.message.reply_text("⌛ That button has expired.")
            return
        await query.message.reply_text(f"› <code>{_esc(text)}</code>"[: fmt.TELEGRAM_LIMIT], parse_mode="HTML")
        await run_turn(app, query.message, text)


# --------------------------------------------------------------------------- turns


async def run_turn(app: App, target: Message, text: str, force_new: bool = False) -> None:
    """Send ``text`` to the agent and stream the reply back into the chat."""
    await _typing(target)
    payload = f"[via Telegram] {text}"
    conv = "" if (force_new or app.fresh_next) else await asyncio.to_thread(app.agent.active_conversation)

    if not conv:
        conv, err = await asyncio.to_thread(app.agent.start_conversation, payload)
        if not conv:
            await target.reply_text(f"❌ Could not start a session: {err}"[: fmt.TELEGRAM_LIMIT])
            return
        app.fresh_next = False
        offset = 0
        await target.reply_text(f"✨ <b>New thread</b> · <code>{_esc(conv[:8])}…</code>", parse_mode="HTML")
    else:
        transcript = app.agent.transcript_paths(conv)[0]
        try:
            offset = transcript.stat().st_size
        except OSError:
            await target.reply_text("❌ Transcript not found; try /new.")
            return
        watch = app.watches.get(conv)
        if watch:  # a follower is already streaming this conversation: just deliver the message
            watch.expected_finals += 1
        ok, err = await asyncio.to_thread(app.agent.send_message, conv, payload)
        if not ok:
            if watch:
                watch.expected_finals -= 1
            await target.reply_text(f"❌ Dispatch failed: {err}"[: fmt.TELEGRAM_LIMIT])
            return
        if watch:
            await target.reply_text("↪ Sent to the running turn.")
            return

    watch = app.watches[conv] = Watch()
    try:
        await _follow(app, target, conv, offset, watch)
    finally:
        app.watches.pop(conv, None)


async def _typing(target: Message) -> None:
    try:
        await target.reply_chat_action("typing")
    except Exception:
        pass


async def _follow(app: App, target: Message, conv: str, offset: int, watch: Watch) -> None:
    transcript = app.agent.transcript_paths(conv)[0]
    loop = asyncio.get_running_loop()
    deadline = loop.time() + app.settings.turn_timeout
    last_typing = last_push = 0.0
    last_label = "⏳ <b>Thinking…</b>"
    status: Optional[Message] = None
    asked: set = set()

    # Bot API 10.0 native ephemeral draft streaming (graceful fallback to an edited HTML pill)
    use_draft = hasattr(target.get_bot(), "send_message_draft")
    draft_id = app.next_draft_id()
    chat_id = target.chat_id

    async def push_progress(label: str) -> None:
        nonlocal status, use_draft, last_push
        last_push = loop.time()
        if use_draft:
            try:
                await target.get_bot().send_message_draft(
                    chat_id=chat_id, draft_id=draft_id, text=label, parse_mode="HTML"
                )
                return
            except Exception as e:
                log.debug("send_message_draft fallback to status pill: %s", e)
                use_draft = False
        try:
            if status:
                await status.edit_text(label, parse_mode="HTML")
            else:
                status = await target.reply_text(label, parse_mode="HTML")
        except Exception:
            pass

    async def drop_status() -> None:
        nonlocal status
        if status:
            try:
                await status.delete()
            except Exception:
                pass
            status = None

    while loop.time() < deadline:
        await asyncio.sleep(POLL_INTERVAL)
        now = loop.time()
        if now - last_typing >= TYPING_INTERVAL:
            last_typing = now
            await _typing(target)
        if use_draft and last_push > 0 and (now - last_push) >= DRAFT_REFRESH:
            await push_progress(last_label)

        steps, offset = await asyncio.to_thread(read_new_steps, transcript, offset)
        for step in steps:
            calls = step.get("tool_calls") or []
            if calls:
                first = calls[0]
                if first.get("name") == "ask_question" and step.get("step_index") not in asked:
                    asked.add(step.get("step_index"))
                    await drop_status()
                    await _forward_questions(app, target, first)
                label = fmt.format_tool_step(first)
                if label != last_label and (now - last_push) >= PILL_INTERVAL:
                    last_label = label
                    await push_progress(label)
                continue

            content = step.get("content")
            if step.get("type") == "PLANNER_RESPONSE" and content:
                if "content" in (step.get("truncated_fields") or []):
                    content = await asyncio.to_thread(app.agent.full_content, conv, step.get("step_index")) or content
                await drop_status()
                text, rows = fmt.extract_buttons(content)
                await send_reply(target, text, _keyboard(app, rows))
                watch.expected_finals -= 1
                if watch.expected_finals <= 0:
                    return
                last_label = "⏳ <b>Thinking…</b>"

    await drop_status()
    await target.reply_text(
        f"⏱ No final answer after {app.settings.turn_timeout // 60} min. The agent may still be working; "
        "send a message to check in."
    )


async def _forward_questions(app: App, target: Message, call: Dict[str, Any]) -> None:
    args = call.get("args", {})
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            args = {}
    for q in (args.get("questions") or [])[:5]:
        options = [str(o) for o in (q.get("options") or [])]
        rows = [[(opt, opt)] for opt in options]
        await target.reply_text(
            f"❓ <b>{_esc(q.get('question', 'Selection required'))}</b>",
            parse_mode="HTML",
            reply_markup=_keyboard(app, rows),
        )


# --------------------------------------------------------------------------- lifecycle


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    if isinstance(context.error, (NetworkError, TimedOut)):
        log.warning("Transient Telegram network error: %s", context.error)
        return
    log.error("Unhandled exception in handler", exc_info=context.error)


async def post_init(application: Application) -> None:
    # Clear the slash-command dropdown so the persistent 2x3 dock is the primary UI
    try:
        await application.bot.delete_my_commands()
        await application.bot.set_chat_menu_button(menu_button=MenuButtonDefault())
    except Exception as e:
        log.debug("Could not clear command menu: %s", e)


async def post_shutdown(application: Application) -> None:
    app: Optional[App] = application.bot_data.get("app")
    if app:
        await app.cancel_tasks()


def _setup_logging(settings: Settings) -> None:
    handlers: List[logging.Handler] = [logging.StreamHandler(sys.stdout)]
    if settings.log_file:
        settings.log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(RotatingFileHandler(settings.log_file, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"))
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers, force=True
    )
    # httpx logs full request URLs at INFO, and Telegram's URL embeds the bot token.
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def build_application(settings: Settings) -> Application:
    daemon = DaemonClient(settings)
    app_state = App(settings=settings, agent=Agent(settings, daemon), daemon=daemon)
    # concurrent_updates: a long agent turn must not block button taps (answers, /new, ...)
    application = (
        ApplicationBuilder()
        .token(settings.bot_token)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .concurrent_updates(True)
        .build()
    )
    application.bot_data["app"] = app_state
    application.add_error_handler(error_handler)
    for name, handler in (
        ("start", start_command),
        ("help", start_command),
        ("menu", start_command),
        ("hide", hide_command),
        ("system", system_command),
        ("session", session_command),
        ("new", new_command),
        ("discover", discover_command),
        ("approve", approve_command),
        ("hub", hub_command),
    ):
        application.add_handler(CommandHandler(name, handler))
    application.add_handler(CallbackQueryHandler(callback_handler))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    return application


def main() -> int:
    try:
        settings = Settings.from_env()
    except ConfigError as e:
        print(f"configuration error: {e}", file=sys.stderr)
        return 2
    _setup_logging(settings)
    application = build_application(settings)
    log.info(
        "Starting bridge (project=%s, trust=%s, allowed users=%d)",
        settings.project_name,
        settings.trust_mode,
        len(settings.allowed_users),
    )
    application.run_polling(bootstrap_retries=-1, drop_pending_updates=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
