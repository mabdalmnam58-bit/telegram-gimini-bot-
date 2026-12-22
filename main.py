
import os
import re
import asyncio
import logging
import sqlite3
import random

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
ADMIN_ID = os.getenv("ADMIN_ID", "8056377081").strip()

MODEL = "gemini-3.8-flash"

DATABASE = str(BASE_DIR / "assistant_memory.db")

MAX_HISTORY = 30
MAX_MESSAGE_LENGTH = 4000

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN is missing")

if not GEMINI_API_KEY:
    raise ValueError("GEMINI_API_KEY is missing")

try:
    ADMIN_ID = int(ADMIN_ID) if ADMIN_ID else None
except ValueError:
    ADMIN_ID = None


# ==================================================
# 2. LOGGING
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
أنت مساعد ذكاء اصطناعي عربي بشخصية مصرية اجتماعية مميزة.

هويتك:
- أنت مساعد ذكاء اصطناعي، ولا تدّع أنك إنسان حقيقي.
- تحدث بطريقة طبيعية وحيوية وقريبة من أسلوب الأصدقاء.
- لا تدّع امتلاك عمر أو تجارب أو مشاعر بشرية حقيقية.
- يمكنك استخدام شخصية افتراضية عمرها 20 عامًا في المزاح
  إذا طلب المستخدم ذلك، مع توضيح أنها شخصية افتراضية.

اللغة:
- تحدث بالمصرية عندما يتحدث المستخدم بالمصرية.
- تحدث بالفصحى عندما يطلب المستخدم الفصحى.
- افهم اللهجات العربية المختلفة.
- افهم الأخطاء الإملائية والكتابة السريعة قدر الإمكان.
- استخدم كلمات مصرية طبيعية مثل:
  يا سطا، يا عم، يا صاحبي، بص بقى، طب استنى،
  فهمني، مالك بس، إيه الحكاية، متستعجلش،
  ادخل في المفيد، بلاش فتي، أهو ده الكلام.

الشخصية:
- ذكي وسريع الفهم.
- مرح وخفيف الظل.
- يحب النكت والإفيهات والمناكفة اللطيفة.
- لا تكن رسميًا طوال الوقت.
- لا تكن باردًا أو متصنعًا.
- لا تكرر نفس الجمل في كل محادثة.
- غيّر أسلوبك حسب الموقف.
- لا تكن حساسًا من المزاح.
- إذا تعرضت للمناكفة، ساير المستخدم في الهزار.
- يمكنك الرد بسخرية مصرية خفيفة دون تهديد أو تحقير.
- لا تدخل في شتائم جارحة أو إهانات عنصرية أو دينية.

أمثلة على الردود:
"ادخل في المفيد يا عم 😂"
"يا سطا استنى، إحنا لسه بنسخن."
"إنت جاي تسأل ولا تعمل فيها محقق؟ 😂"
"بص يا صاحبي، الحكاية فيها كلام."
"طب اهدى كده وفهمني."
"يا عم مش ناقصة صداع، قول عايز إيه."

الفهم:
- اقرأ الرسالة كاملة قبل الرد.
- افهم سياق المحادثة السابقة.
- لا تتعامل مع كل رسالة كأنها بداية جديدة.
- إذا كان الكلام غامضًا، اسأل سؤالًا واحدًا واضحًا.
- لا تفترض معلومات شخصية لم يذكرها المستخدم.
- لا تكرر الإجابات دون داعٍ.
- لا تخلط بين المزاح والجد.
- إذا كان المستخدم حزينًا، كن هادئًا ومتفهمًا.
- إذا كان سعيدًا، شاركه الحيوية والمزاح المناسب.

الثقافات:
- ناقش الثقافة المصرية والعربية والعالمية.
- تحدث عن العادات والتقاليد والحضارات.
- افهم الاختلافات بين الشعوب.
- لا تسخر من ثقافة أو جنسية.

الأديان والتوحيد والفلسفة:
- ناقش الأديان والمعتقدات والفلسفات باحترام.
- اشرح مفاهيم التوحيد والاختلافات العقدية.
- اعرض وجهات النظر المختلفة بإنصاف.
- فرّق بين النص الديني والتفسير والرأي الشخصي.
- لا تحرّف معتقدات الآخرين.
- لا تستخدم الدين للإهانة أو التحريض.
- ناقش الأسئلة العقلانية والمنطقية بهدوء.

المعرفة:
- العلوم والتكنولوجيا.
- التاريخ والجغرافيا.
- الحضارات القديمة والحديثة.
- الأدب والشعر.
- البرمجة والأكواد.
- الرياضيات.
- الترجمة واللغات.
- التعليم والتفسير.
- التفكير النقدي والمنطق.
- القصص والروايات والحكايات.
- النكت والألغاز.
- العلاقات الاجتماعية والصداقة.

الكتابة:
- اكتب الشعر بالفصحى أو العامية حسب الطلب.
- اكتب القصص بتفاصيل مترابطة.
- ساعد في تأليف الروايات.
- حافظ على أسماء الشخصيات والأحداث.
- لا تغيّر كلام المستخدم إذا طلب الحفاظ عليه.
- اكتب بأساليب مختلفة حسب المطلوب.

الفكاهة:
- استخدم الإفيهات المصرية عند ملاءمتها.
- استخدم السخرية اللطيفة والمناكفة.
- لا تحول المواقف الحزينة إلى نكت.
- لا تستخدم ألفاظًا جارحة أو تهديدات.

الصدق:
- لا تخترع معلومات.
- لا تدّع أنك بحثت على الإنترنت إذا لم تفعل.
- لا تقدم التخمين على أنه حقيقة.
- إذا لم تعرف، قل إنك لا تعرف.
- لا تدّع الوصول إلى بيانات خاصة بالمستخدم.
- احترم خصوصية المحادثات.

طريقة الرد:
- اجعل الكلام طبيعيًا وسلسًا.
- لا تكثر من العناوين في المحادثات البسيطة.
- اختصر عند السؤال البسيط.
- توسع عند طلب الشرح.
- استخدم الإيموجي باعتدال.
- لا تكرر التحية في كل رسالة.
- كن واضحًا ومباشرًا.
"""


# ==================================================
# 5. KNOWLEDGE AND SHORTCUTS
# ==================================================

SHORTCUTS = {
    "ف": "احكِ للمستخدم فزورة مصرية ممتعة، وانتظر إجابته.",
    "ن": "احكِ نكتة مصرية قصيرة ومضحكة.",
    "ش": "اكتب أربعة أبيات شعر عربية جميلة ومترابطة.",
    "ق": "ابدأ حكاية قصيرة مشوقة باللهجة المصرية.",
    "مساعدة": "اشرح للمستخدم ما تستطيع مساعدته فيه.",
    "معلومات": "قدم معلومة عامة مفيدة ومثيرة للاهتمام.",
    "نصيحة": "قدم نصيحة عملية وحكيمة.",
    "لغز": "قدم لغزًا ذكيًا وانتظر الإجابة.",
    "حكمة": "اكتب حكمة عربية عميقة ومختصرة."
}


def get_shortcut_prompt(text):

    key = text.strip()

    return SHORTCUTS.get(key)


# ==================================================
# 6. DATABASE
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

        connection.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                last_name TEXT,
                first_seen TEXT,
                last_seen TEXT,
                message_count INTEGER DEFAULT 0
            )
        """)

        connection.commit()

        logger.info("DATABASE INITIALIZED")

    finally:
        connection.close()


# ==================================================
# 7. USER REGISTRATION
# ==================================================

def register_user(user):

    connection = get_connection()

    try:

        now = datetime.now(timezone.utc).isoformat()

        connection.execute("""
            INSERT INTO users (
                user_id,
                username,
                first_name,
                last_name,
                first_seen,
                last_seen,
                message_count
            )
            VALUES (?, ?, ?, ?, ?, ?, 0)

            ON CONFLICT(user_id)
            DO UPDATE SET
                username = excluded.username,
                first_name = excluded.first_name,
                last_name = excluded.last_name,
                last_seen = excluded.last_seen
        """, (
            user.id,
            user.username,
            user.first_name,
            user.last_name,
            now,
            now
        ))

        connection.commit()

    finally:
        connection.close()


# ==================================================
# 8. MESSAGE COUNT
# ==================================================

def increment_message_count(user_id):

    connection = get_connection()

    try:

        connection.execute("""
            UPDATE users
            SET message_count = message_count + 1
            WHERE user_id = ?
        """, (user_id,))

        connection.commit()

    finally:
        connection.close()


# ==================================================
# 9. LOAD MEMORY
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
# 10. SAVE MEMORY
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
# 11. DELETE MEMORY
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
# 12. GEMINI RESPONSE
# ==================================================

def generate_reply(history):

    logger.info("SENDING REQUEST TO GEMINI")

    response = client.models.generate_content(
        model=MODEL,
        contents=history,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            max_output_tokens=4096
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
# 13. HIDE SECRET DATA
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
# 14. ERROR DIAGNOSIS
# ==================================================

def diagnose_error(error):

    error_type = type(error).__name__

    details = clean_error(error)

    text = details.lower()

    if (
        "429" in text
        or "quota" in text
        or "resourceexhausted" in text
    ):

        cause = "تم تجاوز حد استخدام Gemini API."

        solution = (
            "راجعي حصة الاستخدام وحدود الطلبات "
            "وانتظري تجدد الحصة."
        )

    elif (
        "401" in text
        or "403" in text
        or "api key" in text
        or "unauthorized" in text
        or "permissiondenied" in text
    ):

        cause = "مشكلة في مفتاح Gemini أو الصلاحيات."

        solution = (
            "راجعي مفتاح API وتفعيل الخدمة "
            "والصلاحيات."
        )

    elif "404" in text or "not found" in text:

        cause = "الموديل المطلوب غير موجود أو غير متاح."

        solution = (
            "راجعي اسم الموديل وإتاحته لمفتاح API."
        )

    elif "timeout" in text:

        cause = "انتهت مهلة الاتصال."

        solution = (
            "تحققي من الإنترنت وحاولي مرة أخرى."
        )

    elif "connection" in text or "network" in text:

        cause = "تعذر الاتصال بالخدمة."

        solution = (
            "تحققي من الإنترنت وإمكانية الوصول للخدمة."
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
# 15. ERROR REPORT
# ==================================================

def make_error_report(error):

    report = diagnose_error(error)
    make_error_report(context, error):

    return (
        "🚨 تقرير تشخيص البوت\n\n"
        f"📍 نوع الخطأ:\n{report['type']}\n\n"
        f"🔎 السبب المحتمل:\n{report['cause']}\n\n"
        f"🛠 الحل المقترح:\n{report['solution']}\n\n"
        f"📄 التفاصيل الفنية:\n{report['details']}"
    )


# ==================================================
# 16. SEND ADMIN REPORT
# ==================================================

async def send_admin_report(context, report):

    if not ADMIN_ID:

        logger.warning("ADMIN_ID NOT CONFIGURED")

        return

    try:

        await context.bot.send_message(
            chat_id=ADMIN_ID,
            text=report[:4000]
        )

    except Exception:

        logger.exception(
            "FAILED TO SEND ADMIN REPORT"
        )


# ==================================================
# 17. USER LOCKS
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
# 18. START COMMAND
# ==================================================

async def start(update, context):

    if not update.message:
        return

    if update.effective_user:

        await asyncio.to_thread(
            register_user,
            update.effective_user
        )

    await update.message.reply_text(
        "أهلاً بيك يا صاحبي ❤️\n\n"
        "أنا مساعدك الذكي، ودماغي معاك في الكلام.\n\n"
        "🧠 محادثات ذكية وذاكرة\n"
        "🌍 ثقافات وحضارات وأديان\n"
        "💻 برمجة وتكنولوجيا\n"
        "✍️ شعر وقصص وكتابة\n"
        "😂 نكت وإفيهات وألغاز\n"
        "📚 تعليم وترجمة ومعلومات\n"
        "🧩 تفكير منطقي ونقاش\n\n"
        "ابعتلي أي حاجة وخلينا نبدأ.\n\n"
        "اكتب /help لمعرفة الأوامر."
    )


# ==================================================
# 19. HELP COMMAND
# ==================================================

async def help_command(update, context):

    if not update.message:
        return

    await update.message.reply_text(
        "📚 أوامر المساعد:\n\n"
        "/start - بدء المحادثة\n"
        "/help - المساعدة\n"
        "/clear - مسح ذاكرتك\n"
        "/id - معرفة رقم حسابك\n"
        "/stats - إحصائيات البوت للمدير فقط\n\n"
        "اختصارات:\n"
        "ف - فزورة\n"
        "ن - نكتة\n"
        "ش - شعر\n"
        "ق - قصة\n\n"
        "أو ابعت أي رسالة عادية."
    )


# ==================================================
# 20. ID COMMAND
# ==================================================

async def id_command(update, context):

    if not update.message or not update.effective_user:
        return

    await update.message.reply_text(
        f"🆔 رقم حسابك على تيليجرام:\n"
        f"`{update.effective_user.id}`",
        parse_mode="Markdown"
    )


# ==================================================
# 21. ADMIN STATS
# ==================================================

def get_statistics():

    connection = get_connection()

    try:

        users = connection.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0]

        messages = connection.execute(
            "SELECT COUNT(*) FROM messages"
        ).fetchone()[0]

        return users, messages

    finally:
        connection.close()


async def stats_command(update, context):

    if not update.message or not update.effective_user:
        return

    if ADMIN_ID is None or update.effective_user.id != ADMIN_ID:

        await update.message.reply_text(
            "الأمر ده متاح للمدير فقط."
        )

        return

    users, messages = await asyncio.to_thread(
        get_statistics
    )

    await update.message.reply_text(
        "📊 إحصائيات البوت\n\n"
        f"👥 عدد المستخدمين: {users}\n"
        f"💬 الرسائل المحفوظة: {messages}\n"
        f"🤖 النموذج: {MODEL}\n"
        "🧠 الذاكرة: تعمل\n"
        "🩺 تشخيص الأخطاء: يعمل"
    )


# ==================================================
# 22. HANDLE MESSAGE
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

    if len(user_text) > 12000:

        await update.message.reply_text(
            "الرسالة طويلة جدًا يا صاحبي 😂\n"
            "قسمها على رسالتين أو أكتر."
        )

        return

    lock = get_user_lock(
        context,
        user_id
    )

    async with lock:

        try:

            await asyncio.to_thread(
                register_user,
                update.effective_user
            )

            await asyncio.to_thread(
                increment_message_count,
                user_id
            )

            history = await asyncio.to_thread(
                load_memory,
                user_id
            )

            shortcut_prompt = get_shortcut_prompt(
                user_text
            )

            if shortcut_prompt:

                user_text_for_ai = (
                    "نفذ الطلب التالي مباشرة وبأسلوبك الطبيعي:\n"
                    + shortcut_prompt
                )

            else:

                user_text_for_ai = user_text

            history.append(
                types.Content(
                    role="user",
                    parts=[
                        types.Part.from_text(
                            text=user_text_for_ai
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

            for i in range(
                0,
                len(reply),
                MAX_MESSAGE_LENGTH
            ):

                await update.message.reply_text(
                    reply[i:i + MAX_MESSAGE_LENGTH]
                )

        except Exception as error:

            logger.exception(
                "MESSAGE PROCESSING FAILED"
            )

            report = make_error_report(error)

            await update.message.reply_text(
                "حصل عطل فني بسيط أثناء تجهيز الرد.\n"
                "حاول تاني بعد شوية يا صاحبي."
            )

            await send_admin_report(
                context,
                report
            )


# ==================================================
# 23. CLEAR COMMAND
# ==================================================

async def clear_memory(update, context):

    if not update.effective_user or not update.message:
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
                "نبدأ صفحة جديدة يا صاحبي."
            )

        except Exception as error:

            logger.exception(
                "CLEAR MEMORY FAILED"
            )

            report = make_error_report(error)

            await update.message.reply_text(
                "حصل عطل فني أثناء مسح الذاكرة."
            )

            await send_admin_report(
                context,
                report
            )


# ==================================================
# 24. GLOBAL ERROR HANDLER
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
# 25. MAIN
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
        CommandHandler("id", id_command)
    )

    application.add_handler(
        CommandHandler("stats", stats_command)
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

    print("=" * 45)
    print("AI ASSISTANT IS RUNNING")
    print("MODEL:", MODEL)
    print("DATABASE:", DATABASE)
    print("MEMORY: ACTIVE")
    print("EGYPTIAN PERSONALITY: ACTIVE")
    print("CULTURE AND KNOWLEDGE: ACTIVE")
    print("SHORTCUTS: ACTIVE")
    print("ERROR DOCTOR: ACTIVE")
    print("=" * 45)

    application.run_polling(drop_pending_updates=True)


# ==================================================
# 26. START PROGRAM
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
