"""Telegram bot - webhook mode with Supabase memory, FastAPI for Railway free tier."""
import os
import logging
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

from .ai import ask_ai, ask_ai_with_provider
from .memory_supabase import init_db, add_message, get_history, create_video_task, get_latest_task, save_memory, get_memories, build_memory_context, get_memories as get_memories_list
from .intent import classify_intent
from .dispatcher import VideoDispatcher
from .episode_generator import generate_full_episode

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

dispatcher = VideoDispatcher()

# Global application instance
application = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global application
    logger.info("Starting up...")
    TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
    if not TOKEN:
        logger.error("TELEGRAM_BOT_TOKEN not set")
        yield
        return

    try:
        init_db()
    except Exception as e:
        logger.error(f"DB init failed: {e}")

    application = ApplicationBuilder().token(TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("status", status))
    application.add_handler(CommandHandler("memory", memory_cmd))
    application.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), handle_message))

    # Initialize and start the application
    await application.initialize()
    await application.start()

    # Set webhook
    webhook_url = os.getenv("WEBHOOK_URL")
    if webhook_url:
        await application.bot.set_webhook(f"{webhook_url}/webhook")
        logger.info(f"Webhook set to {webhook_url}/webhook")
    else:
        logger.warning("WEBHOOK_URL not set - webhook not configured")

    yield

    # Shutdown
    logger.info("Shutting down...")
    await application.stop()
    await application.shutdown()


app = FastAPI(lifespan=lifespan)


@app.get("/")
async def root():
    return PlainTextResponse("What-If Bot is running 🤖")


@app.get("/health")
async def health():
    return PlainTextResponse("OK")


@app.post("/webhook")
async def webhook(request: Request):
    """Receive Telegram updates via webhook."""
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


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /start - AI-generated greeting with memory context."""
    chat_id = update.effective_chat.id
    user_name = update.effective_user.first_name or "there"
    logger.info(f"Message from {user_name} ({chat_id}): /start")

    memory_ctx = build_memory_context(chat_id)
    memory_part = f"\n\n{memory_ctx}" if memory_ctx else ""

    try:
        msg = ask_ai(
            f"Greet the user warmly in 1-2 sentences and explain this bot creates 'What If' animation videos from their ideas.{memory_part}",
            system="You are a What-If Animation Agent. Be warm, brief, and reference any relevant memories naturally."
        )
    except Exception:
        msg = f"Hello {user_name}! I'm your What-If Animation Agent. Tell me a 'What if...' idea and I'll make a video."

    add_message(chat_id, "bot", msg)
    await update.message.reply_text(msg)


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle all text messages with memory integration."""
    chat_id = update.effective_chat.id
    user_name = update.effective_user.first_name or "there"
    text = update.message.text
    logger.info(f"Message from {user_name} ({chat_id}): {text[:80]}")

    add_message(chat_id, "user", text)
    await context.bot.send_chat_action(chat_id=chat_id, action="typing")

    intent_data = classify_intent(text)
    intent = intent_data.get("intent", "chat")

    if intent == "generate":
        topic = intent_data.get("topic")
        slug = intent_data.get("slug")
        title = intent_data.get("title")

        await update.message.reply_text(f"🎬 Starting video: '{topic}'...")

        # Check if episode template already exists
        if dispatcher.episode_exists(slug):
            await update.message.reply_text(f"📋 Using existing template for '{slug}'...")
            episode_files = None
        else:
            # Generate full episode (all 5 files) using LLM
            try:
                await update.message.reply_text("🧠 Generating complete episode (script + shots + timeline)...")
                episode_files = generate_full_episode(topic, slug, title)
            except Exception as e:
                logger.error(f"Episode generation failed: {e}")
                await update.message.reply_text(f"❌ Failed to generate episode: {e}")
                return

        res = dispatcher.start(slug, topic, title, chat_id, episode_files=episode_files)
        if res["success"]:
            create_video_task(chat_id, slug, topic, title)
            save_memory(chat_id, f"video_topic_{slug}", topic, category="video", source="generation")
            if episode_files:
                await update.message.reply_text("✅ Full episode generated + workflow dispatched! I'll update you on progress.")
            else:
                await update.message.reply_text("✅ Template found + workflow dispatched! I'll update you on progress.")
        else:
            err = res.get("error", "Unknown error")
            await update.message.reply_text(f"❌ Failed: {err}")

    elif intent == "control":
        action = intent_data.get("action")
        if action == "cancel":
            await update.message.reply_text("🛑 Cancelling...")
        elif action == "status":
            task = get_latest_task(chat_id)
            if task:
                await update.message.reply_text(f"📺 {task['topic']}\nStatus: {task['status']}")
            else:
                await update.message.reply_text("No active tasks.")

    else:
        memory_ctx = build_memory_context(chat_id)
        history = get_history(chat_id)
        history_str = "\n".join([f"{m['role']}: {m['content']}" for m in history[-5:]])

        memory_part = f"\n\n{memory_ctx}" if memory_ctx else ""
        prompt = f"Previous conversation:\n{history_str}\n\nUser: {text}\nBot:"
        system = f"You are a helpful What-If Animation Agent. Help brainstorm video ideas.{memory_part}"

        try:
            ai_msg, provider = ask_ai_with_provider(prompt, system=system)
        except Exception:
            ai_msg = "I'm having trouble thinking right now. Try again?"
            provider = "fallback"

        add_message(chat_id, "bot", ai_msg, metadata={"provider": provider})
        await update.message.reply_text(ai_msg)


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    task = get_latest_task(chat_id)
    if task:
        await update.message.reply_text(f"📺 {task['topic']}\nStatus: {task['status']}")
    else:
        await update.message.reply_text("No active tasks.")


async def memory_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /memory command - show or manage memories."""
    chat_id = update.effective_chat.id
    args = context.args
    
    if not args:
        memories = get_memories_list(chat_id, limit=20)
        if not memories:
            await update.message.reply_text("🧠 No memories stored yet. Chat with me to build memories!")
            return
        
        lines = ["🧠 **Your Memories:**"]
        for m in memories:
            lines.append(f"• **{m['key']}** ({m['category']}, {m['confidence']:.1f}): {m['value']}")
        
        await update.message.reply_text("\n".join(lines), parse_mode="Markdown")
        return
    
    subcommand = args[0].lower()
    
    if subcommand == "clear":
        category = args[1] if len(args) > 1 else None
        # Note: clear_memories not in memory_supabase, using category filter
        if category:
            await update.message.reply_text(f"Use /memory to view, then /memory forget <key> for individual deletion")
        else:
            await update.message.reply_text("Use /memory forget <key> to delete individual memories")
    
    elif subcommand == "get" and len(args) > 1:
        key = args[1]
        mem = get_memories(chat_id)
        found = next((m for m in mem if m['key'] == key), None)
        if found:
            await update.message.reply_text(f"🔑 **{found['key']}** ({found['category']}): {found['value']}")
        else:
            await update.message.reply_text(f"Memory '{key}' not found.")
    
    elif subcommand == "set" and len(args) > 2:
        key = args[1]
        value = " ".join(args[2:])
        save_memory(chat_id, key, value, category="manual", confidence=1.0, source="command")
        await update.message.reply_text(f"✅ Saved memory: **{key}** = {value}")
    
    elif subcommand == "forget" and len(args) > 1:
        key = args[1]
        # Direct delete not in memory_supabase, user can overwrite with empty
        await update.message.reply_text(f"To remove '{key}', use /memory set {key} \"\" (empty value)")
    
    else:
        await update.message.reply_text(
            "🧠 **Memory Commands:**\n"
            "/memory - Show all memories\n"
            "/memory get <key> - Get specific memory\n"
            "/memory set <key> <value> - Save a memory\n"
            "/memory forget <key> - Delete a memory (set empty)\n"
            "/memory clear [category] - Clear all memories (not implemented)"
        )


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)