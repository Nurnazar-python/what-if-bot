"""Telegram bot - polling only, no webhook, no FastAPI."""
import os
import logging
from contextlib import contextmanager

from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

from .ai import ask_ai, ask_ai_with_provider
from .memory import init_db, add_message, get_history, create_video_task, get_latest_task
from .intent import classify_intent
from .dispatcher import VideoDispatcher

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

dispatcher = VideoDispatcher()


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /start - AI-generated greeting with fallback."""
    chat_id = update.effective_chat.id
    user_name = update.effective_user.first_name or "there"
    logger.info(f"Message from {user_name} ({chat_id}): /start")

    try:
        msg = ask_ai(
            "Greet the user warmly in 1-2 sentences and explain this bot creates 'What If' animation videos from their ideas.",
            system="You are a What-If Animation Agent. Be warm and brief."
        )
    except Exception:
        msg = f"Hello {user_name}! I'm your What-If Animation Agent. Tell me a 'What if...' idea and I'll make a video."

    add_message(chat_id, "bot", msg)
    await update.message.reply_text(msg)


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle all text messages."""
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

        res = dispatcher.start(slug, topic, title, chat_id)
        if res["success"]:
            create_video_task(chat_id, slug, topic, title)
            await update.message.reply_text("✅ Workflow dispatched! I'll update you on progress.")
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
        history = get_history(chat_id)
        history_str = "\n".join([f"{m['role']}: {m['content']}" for m in history[-5:]])

        prompt = f"Previous conversation:\n{history_str}\n\nUser: {text}\nBot:"
        system = "You are a helpful What-If Animation Agent. Help brainstorm video ideas."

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


def main():
    """Entry point - always polling."""
    logger.info("Bot starting...")

    TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
    if not TOKEN:
        logger.error("TELEGRAM_BOT_TOKEN not set")
        return

    try:
        init_db()
    except Exception as e:
        logger.error(f"DB init failed: {e}")

    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), handle_message))

    logger.info("Bot running - polling for updates...")
    app.run_polling()


if __name__ == "__main__":
    main()