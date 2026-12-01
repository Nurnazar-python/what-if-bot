"""Telegram bot - fully AI-driven conversation, webhook mode, Supabase memory."""
import os
import logging
import re
from contextlib import asynccontextmanager

from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)
from fastapi import FastAPI, Request, Response
from fastapi.responses import PlainTextResponse

from .ai import ask_ai_with_provider
from .memory_supabase import (
    init_db, add_message, get_history, create_video_task, get_latest_task,
    save_memory, get_memories, build_memory_context, get_memories as get_memories_list,
)
from .intent import detect
from .dispatcher import VideoDispatcher
from .state import init_states, get_state, set_state, reset_state
from .script_generator import generate_script
from .github_progress import get_progress
from .ideas import suggest_ideas

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

dispatcher = VideoDispatcher()
application = None

PERSONA = """You are a friendly, imaginative video-production assistant on Telegram.
You chat naturally about story ideas and help people turn them into narrated cutout-style videos.
You have a long-term memory of the user. Never use canned phrases like 'Starting video creation...',
'mp3 ready', 'Workflow dispatched', or 'Template found'. Always sound like a real person who knows the project.
Keep replies to 1-3 short sentences. No emoji unless the user used one."""


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return slug[:40] or "video"


def ai_say(chat_id: int, situation: str, extra: str = "", with_progress: bool = False) -> str:
    """Generate a reply with the AI using memory, history and live Actions progress."""
    memory_ctx = build_memory_context(chat_id)
    history = get_history(chat_id)
    history_str = "\n".join([f"{m['role']}: {m['content']}" for m in history[-8:]])
    if with_progress:
        extra += "\n\nLIVE RENDER PROGRESS (read from GitHub Actions):\n" + get_progress()
    system = f"{PERSONA}\n\n{memory_ctx}\n{extra}" if memory_ctx else f"{PERSONA}\n{extra}"
    prompt = f"Recent conversation:\n{history_str}\n\nCurrent situation: {situation}\n\nYour next message to the user:"
    try:
        msg, provider = ask_ai_with_provider(prompt, system=system)
        if not msg or not msg.strip():
            raise ValueError("empty AI reply")
    except Exception as e:
        logger.error(f"AI reply failed: {e}")
        msg = "Tell me a bit more about what you have in mind."
        provider = "fallback"
    add_message(chat_id, "bot", msg, metadata={"provider": provider})
    return msg


@asynccontextmanager
async def lifespan(app: FastAPI):
    global application
    logger.info("Starting up...")
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        logger.error("TELEGRAM_BOT_TOKEN not set")
        yield
        return

    try:
        init_db()
        init_states()
    except Exception as e:
        logger.error(f"DB init failed: {e}")

    application = ApplicationBuilder().token(token).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("status", status))
    application.add_handler(CommandHandler("memory", memory_cmd))
    application.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), handle_message))

    await application.initialize()
    await application.start()

    webhook_url = os.getenv("WEBHOOK_URL")
    if webhook_url:
        await application.bot.set_webhook(f"{webhook_url}/webhook")
        logger.info(f"Webhook set to {webhook_url}/webhook")

    yield

    logger.info("Shutting down...")
    await application.stop()
    await application.shutdown()


app = FastAPI(lifespan=lifespan)


@app.get("/")
async def root():
    return PlainTextResponse("Video bot is running")


@app.get("/health")
async def health():
    return PlainTextResponse("OK")


@app.post("/webhook")
async def webhook(request: Request):
    if application is None:
        return Response(status_code=503)
    try:
        data = await request.json()
        update = Update.de_json(data, application.bot)
        await application.process_update(update)
        return Response(status_code=200)
    except Exception as e:
        logger.error(f"Webhook error: {e}")
        return Response(status_code=500)


@app.post("/workflow_done")
async def workflow_done(request: Request):
    """GitHub Actions calls this when a render finishes; the bot replies with AI-generated news."""
    try:
        data = await request.json()
        secret = os.getenv("WORKFLOW_CALLBACK_SECRET")
        if secret and data.get("secret") != secret:
            return Response(status_code=403)
        chat_id = int(data["chat_id"])
        status_text = data.get("status", "done")
        url = data.get("url")
        title = data.get("title", "your video")
        kind = data.get("kind", "final")
        stage = data.get("stage", "")
        if kind == "progress":
            situation = (
                f"Live update from the render pipeline for '{title}': stage '{stage}' is now {status_text}. "
                "Tell the user this one step in a short, natural, specific sentence. "
                "Do not claim the whole video is done. Do not use canned phrases."
            )
        else:
            situation = (
                f"The video '{title}' just finished rendering. Outcome: {status_text}. "
                + (f"YouTube link: {url}. " if url else "There is no link because it failed. ")
                + "Tell the user naturally what happened; if it succeeded, share the link with excitement."
            )
        msg = ai_say(chat_id, situation, with_progress=(kind != "progress"))
        if application:
            await application.bot.send_message(chat_id=chat_id, text=msg)
        return Response(status_code=200)
    except Exception as e:
        logger.error(f"Workflow callback error: {e}")
        return Response(status_code=500)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user_name = update.effective_user.first_name or "there"
    logger.info(f"/start from {user_name} ({chat_id})")
    reset_state(chat_id)
    msg = ai_say(chat_id, f"{user_name} just started the bot. Greet them and explain you make narrated cutout-style videos, in Shorts (60-90s vertical) or Full (9-12 min widescreen).")
    await update.message.reply_text(msg)


def _dispatch(chat_id: int, title: str, topic: str, slug: str, fmt: str) -> bool:
    narration = generate_script(title or slug, topic or title or slug, fmt)
    res = dispatcher.start(slug, topic or title, title, chat_id, video_format=fmt, narration=narration)
    if res.get("success"):
        create_video_task(chat_id, slug, topic or title, title)
        save_memory(chat_id, f"video_{slug}", f"{title} ({fmt})", category="video", source="generation")
        return True
    logger.error(f"Dispatch failed: {res.get('error')}")
    return False


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    text = update.message.text
    logger.info(f"Message from {chat_id}: {text[:80]}")
    add_message(chat_id, "user", text)
    await context.bot.send_chat_action(chat_id=chat_id, action="typing")

    state = get_state(chat_id)
    stage = state.get("stage", "idle")

    if stage == "awaiting_details":
        details = detect(text)
        title = details.get("title") or (text.strip() if len(text.strip()) < 70 else None)
        topic = details.get("topic") or (None if title else text.strip())
        if not title or not topic:
            ideas = suggest_ideas(text)
            msg = ai_say(chat_id,
                f"The user replied but I still need both a title and what the video is about. "
                f"Ask for BOTH in one short question. Offer these ideas to make it easy: {ideas}",
                extra=f"Creative suggestions to offer:\n{ideas}")
            await update.message.reply_text(msg)
            return
        slug = details.get("slug") or slugify(title)
        set_state(chat_id, stage="awaiting_format", title=title, topic=topic, slug=slug)
        msg = ai_say(chat_id, f"The user settled on title '{title}' about '{topic}'. Ask once which format: Short (60-90s vertical) or Full (9-12 min widescreen).")
        await update.message.reply_text(msg)
        return

    if stage == "awaiting_format":
        fmt_result = detect(f"Format selection: {text}. Which format does the user want, short or long?")
        fmt = fmt_result.get("format")
        if fmt not in ("short", "long"):
            msg = ai_say(chat_id, "The user did not clearly pick a format. Ask again whether they want Short (60-90s vertical) or Full (9-12 min widescreen).")
            await update.message.reply_text(msg)
            return
        reset_state(chat_id)
        ok = _dispatch(chat_id, state.get("title"), state.get("topic"), state.get("slug"), fmt)
        situation = (
            f"The user confirmed '{fmt}' format for the video '{state.get('title')}' about '{state.get('topic')}'. "
            + ("Tell them in one lively line that you're making it now and will keep them posted as each stage finishes. " if ok else "The dispatch failed; tell them honestly and ask them to try again. ")
        )
        await update.message.reply_text(ai_say(chat_id, situation, with_progress=ok))
        return

    result = detect(text)
    if not result.get("wants_video"):
        msg = ai_say(chat_id, f"The user said: {text}. Respond naturally as a friend and creative partner.")
        await update.message.reply_text(msg)
        return

    topic = result.get("topic")
    title = result.get("title")
    fmt = result.get("format")
    slug = result.get("slug") or slugify(title or topic or text)

    if not title or not topic:
        ideas = suggest_ideas(topic or text)
        set_state(chat_id, stage="awaiting_details", topic=topic, slug=slug)
        msg = ai_say(chat_id,
            f"The user wants a video but has not clearly given BOTH a title and what it is about. "
            f"Ask for both together in ONE short, friendly question. Then offer 3 concrete ideas to choose from.",
            extra=f"Creative ideas you may offer (pick from these, do not invent others):\n{ideas}")
    elif fmt not in ("short", "long"):
        set_state(chat_id, stage="awaiting_format", topic=topic, title=title, slug=slug)
        msg = ai_say(chat_id, f"The user wants a video titled '{title}' about {topic or title}. Ask which format: Short (60-90s vertical) or Full (9-12 min widescreen).")
    else:
        reset_state(chat_id)
        ok = _dispatch(chat_id, title, topic, slug, fmt)
        situation = (
            f"The user requested the video '{title}' about '{topic}' in {fmt} format. "
            + ("Confirm with a lively, specific line and say you'll report each stage as it happens. " if ok else "Tell them the request could not be started and ask them to retry. ")
        )
        msg = ai_say(chat_id, situation, with_progress=ok)
    await update.message.reply_text(msg)


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    task = get_latest_task(chat_id)
    if task:
        situation = f"The user asked for a status update on '{task['topic']}'. Use the live Actions log below to tell them exactly which stage it is at and what has finished. Be specific, 2-3 sentences."
    else:
        situation = "The user asked for a status update, but there is no video task yet. Tell them naturally."
    await update.message.reply_text(ai_say(chat_id, situation, with_progress=True))


async def memory_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    args = context.args or []
    if not args:
        memories = get_memories_list(chat_id, limit=20)
        if not memories:
            await update.message.reply_text("No memories stored yet. Chat with me and I'll remember the useful bits.")
            return
        lines = ["Your memories:"]
        for m in memories:
            lines.append(f"• {m['key']} ({m['category']}): {m['value']}")
        await update.message.reply_text("\n".join(lines))
        return
    if args[0].lower() == "set" and len(args) > 2:
        key = args[1]
        value = " ".join(args[2:])
        save_memory(chat_id, key, value, category="manual", confidence=1.0, source="command")
        await update.message.reply_text(f"Saved: {key} = {value}")
    elif args[0].lower() in ("get", "forget") and len(args) > 1:
        key = args[1]
        found = next((m for m in get_memories(chat_id) if m["key"] == key), None)
        await update.message.reply_text(f"{key}: {found['value']}" if found else f"No memory called '{key}'.")
    else:
        await update.message.reply_text("Use /memory, /memory set <key> <value>, /memory get <key>.")


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
