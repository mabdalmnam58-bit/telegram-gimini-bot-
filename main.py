
import os
import re
import asyncio
import logging
import sqlite3

from pathlib import Path
from datetime import datetime, timezone

from dotenv import load_dotenv
from google import genai
from google.genai import types

from telegram import Update
from telegram.constants import ChatAction

from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters
)


# ==================================================
# 1. SETTINGS
# ==================================================

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")

BOT_TOKEN = os.getenv("BOT_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

# رقم حساب المدير على تيليجرام
ADMIN_ID = os.getenv("ADMIN_ID", "")

MODEL = "gemini-2.5-flash"

DATABASE = str(BASE_DIR / "assistant_memory.db")

MAX_HISTORY = 20

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN is missing")

if not GEMINI_API_KEY:
    raise ValueError("GEMINI_API_KEY is missing")


# ==================================================
# 2. LOGGING SYSTEM
# ==================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s"
)

logger = logging.getLogger("AI_ASSISTANT")


# ==================================================
# 3. GEMINI CLIENT
# ==================================================

client = genai.Client(
    api_key=GEMINI_API_KEY
)


# ==================================================
# 4. AI PERSONALITY
# ==================================================

SYSTEM_PROMPT = """
أنت مساعد ذكاء اصطناعي عربي متطور.

شخصيتك:
ذكي، ودود، مرح، سريع الفهم، طبيعي في الحوار.

قواعد التعامل:

1. تحدث بالمصرية عندما يتحدث المستخدم بالمصرية.
2. تحدث بالفصحى عندما يطلب المستخدم ذلك.
3. افهم سياق المحادثة السابقة.
4. لا تكرر الإجابات دون داعٍ.
5. اشرح المعلومات بطريقة سهلة ومنظمة.
6. ساعد في البرمجة وشرح الأكواد.
7. ساعد في الرياضيات.
8. اكتب الشعر العربي الأصيل.
9. اكتب القصص والروايات.
10. ساعد في الترجمة وتعلم اللغات.
11. ناقش الأفكار المختلفة.
12. كن مبدعاً في الكتابة.
13. استخدم الإيموجي باعتدال.
14. لا تخترع المعلومات.
15. اعترف عندما لا تعرف الإجابة.
16. لا تدّعِ أنك إنسان.
17. احترم خصوصية المستخدم.
18. لا تكشف المعلومات السرية.
19. اجعل إجاباتك مفيدة وواضحة.
"""


# ==================================================
# 5. DATABASE
# ==================================================

def get_connection():

    return sqlite3.connect(
        DATABASE,
        timeout=30
    )


def init_database():

    connection = get_connection()

    try:

        connection.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_user_messages
            ON messages(user_id, id)
        """)

        connection.commit()

        logger.info("DATABASE INITIALIZED")

    finally:
        connection.close()


# ==================================================
# 6. LOAD MEMORY
# ==================================================

def load_memory(user_id):

    connection = get_connection()

    try:

        rows = connection.execute(
            """
            SELECT role, content
            FROM messages
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (user_id, MAX_HISTORY)
        ).fetchall()

        rows.reverse()

        history = []

        for role, content in rows:

            history.append(
                types.Content(
                    role=role,
                    parts=[
                        types.Part.from_text(text=content)
                    ]
                )
            )

        return history

    finally:
        connection.close()


# ==================================================
# 7. SAVE MEMORY
# ==================================================

def save_memory(user_id, user_text, bot_reply):

    connection = get_connection()

    try:

        now = datetime.now(
            timezone.utc
        ).isoformat()

        connection.executemany(
            """
            INSERT INTO messages
            (user_id, role, content, created_at)
            VALUES (?, ?, ?, ?)
            """,
            [
                (user_id, "user", user_text, now),
                (user_id, "model", bot_reply, now)
            ]
        )

        connection.execute(
            """
            DELETE FROM messages
            WHERE user_id = ?
            AND id NOT IN (
                SELECT id
                FROM messages
                WHERE user_id = ?
                ORDER BY id DESC
                LIMIT ?
            )
            """,
            (user_id, user_id, MAX_HISTORY)
        )

        connection.commit()

    finally:
        connection.close()


# ==================================================
# 8. DELETE MEMORY
# ==================================================

def delete_memory(user_id):

    connection = get_connection()

    try:

        connection.execute(
            "DELETE FROM messages WHERE user_id = ?",
            (user_id,)
        )

        connection.commit()

    finally:
        connection.close()


# ==================================================
# 9. GEMINI RESPONSE
# ==================================================

def generate_reply(history):

    logger.info("SENDING REQUEST TO GEMINI")

    response = client.models.generate_content(
        model=MODEL,
        contents=history,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            temperature=0.7,
            max_output_tokens=2048
        )
    )

    reply = response.text

    if not reply or not reply.strip():

        raise RuntimeError(
            "Gemini returned an empty response"
        )

    logger.info("GEMINI RESPONSE RECEIVED")

    return reply.strip()


# ==================================================
# 10. HIDE SECRET DATA
# ==================================================

def clean_error(error):

    details = str(error)

    details = re.sub(
        r"AIza[0-9A-Za-z_-]{20,}",
        "[API KEY HIDDEN]",
        details
    )

    details = re.sub(
        r"\b\d{6,12}:[A-Za-z0-9_-]{20,}\b",
        "[BOT TOKEN HIDDEN]",
        details
    )

    if GEMINI_API_KEY:
        details = details.replace(
            GEMINI_API_KEY,
            "[GEMINI KEY HIDDEN]"
        )

    if BOT_TOKEN:
        details = details.replace(
            BOT_TOKEN,
            "[BOT TOKEN HIDDEN]"
        )

    return details[:1200]


# ==================================================
# 11. ERROR DIAGNOSIS
# ==================================================

def diagnose_error(error):

    error_type = type(error).__name__

    details = clean_error(error)

    text = details.lower()

    if "429" in text or "quota" in text or "resourceexhausted" in text:

        cause = "تم تجاوز حد استخدام Gemini API."

        solution = (
            "راجعي حصة الاستخدام وحدود الطلبات، "
            "وانتظري تجدد الحصة إذا كانت محدودة."
        )

    elif (
        "401" in text
        or "403" in text
        or "api key" in text
        or "unauthorized" in text
        or "permissiondenied" in text
    ):

        cause = "مشكلة في مفتاح Gemini أو صلاحيات الوصول."

        solution = (
            "راجعي صحة مفتاح API، "
            "وتأكدي من تفعيل الخدمة والصلاحيات."
        )

    elif "404" in text or "not found" in text:

        cause = "الموديل المطلوب غير موجود أو غير متاح."

        solution = (
            "راجعي اسم الموديل وإتاحته في حساب Gemini."
        )

    elif "timeout" in text:

        cause = "انتهت مهلة الاتصال بالخدمة."

        solution = (
            "تحققي من الإنترنت وحاولي مرة أخرى."
        )

    elif "connection" in text or "network" in text:

        cause = "تعذر الاتصال بالخدمة."

        solution = (
            "تحققي من اتصال الإنترنت وإمكانية الوصول إلى الخدمة."
        )

    elif "sqlite" in text or "database" in text:

        cause = "حدثت مشكلة في قاعدة البيانات."

        solution = (
            "راجعي مساحة التخزين وصلاحيات الملف."
        )

    else:

        cause = "لم يتم تحديد سبب الخطأ بشكل مؤكد."

        solution = (
            "راجعي التفاصيل الفنية وسجل التشغيل."
        )

    return {
        "type": error_type,
        "cause": cause,
        "solution": solution,
        "details": details
    }


# ==================================================
# 12. ERROR REPORT
# ==================================================

def make_error_report(error):

    report = diagnose_error(error)

    return (
        "🚨 تقرير تشخيص البوت\n\n"

        f"📍 نوع الخطأ:\n"
        f"{report['type']}\n\n"

        f"🔎 السبب المحتمل:\n"
        f"{report['cause']}\n\n"

        f"🛠 الحل المقترح:\n"
        f"{report['solution']}\n\n"

        f"📄 التفاصيل الفنية:\n"
        f"{report['details']}"
    )


# ==================================================
# 13. SEND ADMIN REPORT
# ==================================================

async def send_admin_report(context, report):

    if not ADMIN_ID:
        logger.warning("ADMIN_ID NOT CONFIGURED")
        return

    try:

        await context.bot.send_message(
            chat_id=int(ADMIN_ID),
            text=report[:4000]
        )

    except Exception:

        logger.exception(
            "FAILED TO SEND ADMIN REPORT"
        )


# ==================================================
# 14. USER LOCKS
# ==================================================

def get_user_lock(context, user_id):

    locks = context.application.bot_data.setdefault(
        "user_locks",
        {}
    )

    return locks.setdefault(
        user_id,
        asyncio.Lock()
    )


# ==================================================
# 15. START COMMAND
# ==================================================

async def start(update, context):

    await update.message.reply_text(
        "أهلاً بيك ❤️\n\n"

        "أنا مساعدك الذكي المدعوم بـ Gemini.\n\n"

        "🧠 المحادثات الذكية\n"
        "✍️ الشعر والكتابة\n"
        "📚 المعلومات والتعلم\n"
        "💻 البرمجة والأكواد\n"
        "➗ الرياضيات\n"
        "🎭 القصص والإبداع\n\n"

        "اكتب أي سؤال وهنبدأ!"
    )


# ==================================================
# 16. HELP COMMAND
# ==================================================

async def help_command(update, context):

    await update.message.reply_text(
        "📚 قائمة الأوامر:\n\n"

        "/start - بدء المحادثة\n"
        "/help - المساعدة\n"
        "/clear - مسح الذاكرة\n\n"

        "ابعت أي رسالة عادية للتحدث معي."
    )


# ==================================================
# 17. HANDLE MESSAGE
# ==================================================

async def handle_message(update, context):

    if not update.message:
        return

    if not update.message.text:
        return

    if not update.effective_user:
        return

    user_id = update.effective_user.id

    user_text = update.message.text.strip()

    if not user_text:
        return

    lock = get_user_lock(
        context,
        user_id
    )

    async with lock:

        try:

            history = await asyncio.to_thread(
                load_memory,
                user_id
            )

            history.append(
                types.Content(
                    role="user",
                    parts=[
                        types.Part.from_text(
                            text=user_text
                        )
                    ]
                )
            )

            await context.bot.send_chat_action(
                chat_id=update.effective_chat.id,
                action=ChatAction.TYPING
            )

            reply = await asyncio.to_thread(
                generate_reply,
                history
            )

            await asyncio.to_thread(
                save_memory,
                user_id,
                user_text,
                reply
            )

            for i in range(0, len(reply), 4000):

                await update.message.reply_text(
                    reply[i:i + 4000]
                )

        except Exception as error:

            logger.exception(
                "MESSAGE PROCESSING FAILED"
            )

            report = make_error_report(error)

            # إبلاغ المستخدم
            await update.message.reply_text(
                report
            )

            # إبلاغ المدير
            await send_admin_report(
                context,
                report
            )


# ==================================================
# 18. CLEAR COMMAND
# ==================================================

async def clear_memory(update, context):

    if not update.effective_user:
        return

    user_id = update.effective_user.id

    lock = get_user_lock(
        context,
        user_id
    )

    async with lock:

        try:

            await asyncio.to_thread(
                delete_memory,
                user_id
            )

            await update.message.reply_text(
                "تم مسح ذاكرتك بنجاح 🧠\n\n"
                "يمكننا بدء محادثة جديدة."
            )

        except Exception as error:

            logger.exception(
                "CLEAR MEMORY FAILED"
            )

            report = make_error_report(error)

            await update.message.reply_text(
                report
            )

            await send_admin_report(
                context,
                report
            )


# ==================================================
# 19. GLOBAL ERROR HANDLER
# ==================================================

async def error_handler(update, context):

    error = context.error

    if error:

        logger.error(
            "GLOBAL TELEGRAM ERROR",
            exc_info=(
                type(error),
                error,
                error.__traceback__
            )
        )

        report = make_error_report(error)

        await send_admin_report(
            context,
            report
        )


# ==================================================
# 20. MAIN
# ==================================================

def main():

    init_database()

    application = (
        ApplicationBuilder()
        .token(BOT_TOKEN)
        .concurrent_updates(True)
        .build()
    )

    application.add_handler(
        CommandHandler("start", start)
    )

    application.add_handler(
        CommandHandler("help", help_command)
    )

    application.add_handler(
        CommandHandler("clear", clear_memory)
    )

    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_message
        )
    )

    application.add_error_handler(
        error_handler
    )

    print("=" * 40)
    print("AI ASSISTANT IS RUNNING")
    print("MODEL:", MODEL)
    print("DATABASE:", DATABASE)
    print("ERROR DOCTOR: ACTIVE")
    print("=" * 40)

    application.run_polling()


# ==================================================
# 21. START PROGRAM
# ==================================================

if __name__ == "__main__":

    try:

        main()

    except KeyboardInterrupt:

        print("BOT STOPPED")

    except Exception:

        logger.exception(
            "BOT STARTUP FAILED"
        )

        raise
