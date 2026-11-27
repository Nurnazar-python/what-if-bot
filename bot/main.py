"""Telegram bot handlers and main entry point."""
import os
import time
import logging
from contextlib import asynccontextmanager
from typing import Optional

from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)
from fastapi import FastAPI, Request, Response
import uvicorn

from .ai import ask_ai, ask_ai_with_provider
from .memory import init_db, add_message, get_history, create_video_task, get_latest_task
from .intent import classify_intent
from .dispatcher import VideoDispatcher

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Global bot application
bot_app = None
dispatcher = VideoDispatcher()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """FastAPI lifespan: initialize/start bot on startup, stop/shutdown on shutdown."""
    global bot_app
    
    # Startup
    TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
    if not TOKEN:
        logger.error("TELEGRAM_BOT_TOKEN not set")
    else:
        # Build application
        bot_app = ApplicationBuilder().token(TOKEN).build()
        bot_app.add_handler(CommandHandler("start", start))
        bot_app.add_handler(CommandHandler("status", status))
        bot_app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), handle_message))
        
        # Initialize and start the bot application
        await bot_app.initialize()
        await bot_app.start()
        logger.info("Bot application initialized and started")
        
        # Set webhook
        webhook_url = os.getenv("WEBHOOK_URL")
        if webhook_url:
            await bot_app.bot.set_webhook(webhook_url)
            logger.info(f"Webhook set to {webhook_url}")
    
    # Initialize DB
    try:
        init_db()
    except Exception as e:
        logger.error(f"DB init failed: {e}")
    
    yield
    
    # Shutdown
    if bot_app:
        await bot_app.stop()
        await bot_app.shutdown()
        logger.info("Bot application stopped and shut down")


# FastAPI app with lifespan
app = FastAPI(lifespan=lifespan)
dispatcher = VideoDispatcher()


@app.get("/health")
def health():
    """Health check for UptimeRobot."""
    return {"status": "alive", "time": time.time()}


@app.post("/webhook")
async def webhook(request: Request):
    """Entry point for Telegram webhooks."""
    global bot_app
    if not bot_app:
        return Response(status_code=503, content="Bot not initialized")
    data = await request.json()
    update = Update.de_json(data, bot_app.bot)
    await bot_app.process_update(update)
    return Response(status_code=200)


# Telegram Handlers
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /start command with AI-generated greeting."""
    chat_id = update.effective_chat.id
    user_name = update.effective_user.first_name
    
    # Get conversation history to personalize
    history = get_history(chat_id)
    is_returning = len(history) > 0
    
    if is_returning:
        # Returning user - ask AI to generate a personalized welcome back
        prompt = f"User {user_name} is starting the bot again. They've talked before. Give a brief, friendly, varied welcome back message (1-2 sentences). Mention you remember them. Be creative and different each time."
        system = "You are a What-If Animation Agent. Be brief, warm, and varied."
    else:
        # New user - ask AI to generate a fresh welcome
        prompt = f"New user {user_name} just started the bot. Give a brief, exciting welcome introducing yourself as a What-If Animation Agent who can create videos from their ideas. 2-3 sentences max. Be creative and different each time."
        system = "You are a What-If Animation Agent. Be exciting, brief, and varied."
    
    try:
        msg = ask_ai(prompt, system=system)
    except Exception:
        # Fallback if AI fails
        msg = f"Hello {user_name}! I'm your What-If Animation Agent. Ready to turn your 'what if' ideas into videos?"
    
    add_message(chat_id, "bot", msg)
    await update.message.reply_text(msg)


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle natural language messages."""
    chat_id = update.effective_chat.id
    text = update.message.text
    
    # Store user message
    add_message(chat_id, "user", text)
    
    # Send typing action
    await context.bot.send_chat_action(chat_id=chat_id, action="typing")
    
    # Classify intent
    intent_data = classify_intent(text)
    intent = intent_data.get("intent", "chat")
    
    if intent == "generate":
        topic = intent_data.get("topic")
        slug = intent_data.get("slug")
        title = intent_data.get("title")
        
        await update.message.reply_text(f"🎬 That sounds like a great idea! Starting video generation for: '{topic}'...")
        
        # Dispatch to GitHub
        res = dispatcher.start(slug, topic, title, chat_id)
        if res["success"]:
            create_video_task(chat_id, slug, topic, title)
            await update.message.reply_text("✅ Workflow dispatched! I'll keep you updated on the progress.")
        else:
            err = res.get("error", "Unknown error")
            await update.message.reply_text(f"❌ Failed to start generation: {err}")
            
    elif intent == "control":
        action = intent_data.get("action")
        if action == "cancel":
            await update.message.reply_text("🛑 Cancelling the current operation...")
            # Note: Implement actual GitHub Action cancellation if needed
        elif action == "status":
            task = get_latest_task(chat_id)
            if task:
                status_msg = f"📺 Latest Task: {task['topic']}\nStatus: {task['status']}\nUpdated: {task['updated_at']}"
                await update.message.reply_text(status_msg)
            else:
                await update.message.reply_text("No active tasks found.")
                
    else:  # Default: chat
        history = get_history(chat_id)
        history_str = "\n".join([f"{m['role']}: {m['content']}" for m in history[-5:]])
        
        prompt = f"Previous conversation:\n{history_str}\n\nUser: {text}\nBot:"
        system = "You are a helpful and creative What-If Animation Agent. You help the user brainstorm ideas for videos and control the video generation bot."
        
        ai_msg, provider = ask_ai_with_provider(prompt, system=system)
        add_message(chat_id, "bot", ai_msg, metadata={"provider": provider})
        await update.message.reply_text(ai_msg)


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /status command."""
    chat_id = update.effective_chat.id
    task = get_latest_task(chat_id)
    if task:
        msg = f"📺 Status for: {task['topic']}\n" \
              f"Current phase: {task['status']}\n" \
              f"Last updated: {task['updated_at']}"
        await update.message.reply_text(msg)
    else:
        await update.message.reply_text("No active or recent video tasks found.")


if __name__ == "__main__":
    # For local testing with polling ONLY - skip if running in Railway/webhook mode
    # Railway sets these environment variables
    is_railway = bool(
        os.getenv("RAILWAY_ENVIRONMENT")
        or os.getenv("WEBHOOK_URL")
        or os.getenv("RAILWAY_STATIC_URL")
        or os.getenv("RAILWAY_SERVICE_NAME")
        or os.getenv("RAILWAY_PROJECT_NAME")
        or (os.getenv("PORT") and os.getenv("RAILWAY_ENVIRONMENT") is not None)
    )
    # Also check if we're in a container (Railway runs in containers)
    if not is_railway:
        # Check if running in Railway container by checking for typical Railway paths
        is_railway = os.path.exists("/app") and os.getenv("PORT") is not None
    
    if is_railway:
        logger.info("Railway/webhook environment detected - skipping polling (webhook mode active)")
    else:
        # For local testing with polling
        TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
        if not TOKEN:
            logger.error("TELEGRAM_BOT_TOKEN not set")
        else:
            # Build a separate app for polling
            polling_app = ApplicationBuilder().token(TOKEN).build()
            polling_app.add_handler(CommandHandler("start", start))
            polling_app.add_handler(CommandHandler("status", status))
            polling_app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), handle_message))
            
            # Initialize DB
            try:
                init_db()
            except Exception as e:
                logger.error(f"DB init failed: {e}")
            
            logger.info("Starting bot polling (local mode)...")
            polling_app.run_polling()