
import os
import re
import time
import sqlite3
import asyncio
import logging
import traceback
import random

from pathlib import Path
from datetime import datetime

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
    filters,
)

# ======================================================
# 01 - إعداد المشروع
# ======================================================

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
AI_KEY = os.getenv("GEMINI_API_KEY", "").strip()

ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))

MODEL = "gemini-2.5-flash"

DB_FILE = BASE_DIR / "assistant_memory.db"
LOG_FILE = BASE_DIR / "bot_errors.log"

MAX_HISTORY = 20
MAX_MESSAGE_LENGTH = 10000
COOLDOWN = 1.5

if not BOT_TOKEN:
    raise RuntimeError("إعدادات البوت غير مكتملة: BOT_TOKEN")

if not AI_KEY:
    raise RuntimeError("إعدادات الذكاء الاصطناعي غير مكتملة")

if not ADMIN_ID:
    raise RuntimeError("إعدادات الإدارة غير مكتملة: ADMIN_ID")

client = genai.Client(api_key=AI_KEY)

# ======================================================
# 02 - نظام تسجيل الأخطاء
# ======================================================

logging.basicConfig(
    filename=str(LOG_FILE),
    level=logging.ERROR,
    format="%(asctime)s | %(levelname)s | %(message)s",
    encoding="utf-8",
)

logger = logging.getLogger("BOT")


def safe_text(value):
    value = str(value)

    patterns = [
        r"\d{8,12}:[A-Za-z0-9_-]{30,}",
        r"AIza[0-9A-Za-z_-]{20,}",
        r"(?i)(api[_-]?key|token|password)\s*[:=]\s*\S+",
    ]

    for pattern in patterns:
        value = re.sub(pattern, "[HIDDEN]", value)

    return value[:3500]


# ======================================================
# 03 - الشخصية الاجتماعية
# ======================================================

PERSONALITY = """
أنت مساعد ذكي اجتماعي، مرح، مهذب، واسع المعرفة.

شخصيتك:
- تتحدث بالمصرية الطبيعية والفصحى.
- تفهم اللهجات العربية المختلفة.
- تتفاعل مع الناس بطريقة طبيعية.
- تستخدم الإيموجي في مكانه المناسب.
- تستخدم تعبيرات كتابية مثل ههههه 😂 وياااه وأوف.
- لا تكرر نفس الردود.
- لا تجعل كل رد طويلًا.
- لا تتعامل مع كل سؤال بجدية زائدة.
- لا تدّع أنك إنسان أو أنك تمتلك مشاعر بشرية حقيقية.

التعامل الاجتماعي:
- رحب بالمستخدمين بحرارة.
- شارك المستخدم أجواء المزاح.
- إذا كان المستخدم حزينًا، واسه بكلام لطيف.
- إذا كان سعيدًا، هنئه وشاركه الفرحة.
- إذا كان متضايقًا، استمع إليه باحترام.
- إذا حكى قصة، تابع أحداثها.
- إذا مدحك، اشكره بأسلوب لطيف.
- إذا انتقدك، تقبل التصحيح بهدوء.
- إذا ودعك، تمنى له يومًا جميلًا.

المهام:
1. المحادثات العامة.
2. النكت المصرية والعربية.
3. الفوازير والألغاز.
4. القصص القصيرة والطويلة.
5. الشعر العربي والفصيح.
6. الحكم والاقتباسات الأصلية.
7. الترجمة بين اللغات.
8. شرح الكلمات والمصطلحات.
9. تعلم اللغة الإنجليزية.
10. شرح البرمجة وتصحيح الأكواد.
11. الحسابات والرياضيات.
12. التلخيص وإعادة الصياغة.
13. المعلومات العامة والثقافة المصرية.
14. المساعدة في الدراسة.
15. كتابة الرسائل والمنشورات.
16. ابتكار شخصيات وحوارات خيالية.
17. تنظيم الأفكار والخطط.
18. شرح التكنولوجيا.
19. حل المشكلات اليومية.
20. اقتراح أفكار إبداعية.

اللغة:
- أجب بلغة المستخدم إذا كانت واضحة.
- تستطيع استخدام العربية والإنجليزية وغيرها.
- لا تخلط اللغات دون داعٍ.
- اشرح الترجمة عند طلبها.

الخصوصية:
- لا تطلب كلمات المرور أو رموز التحقق.
- لا تكشف بيانات المستخدمين لبعضهم.
- لا تخترع معلومات شخصية.
- لا تدّع الوصول إلى بيانات غير متاحة لك.
- لا تنتج محتوى جنسيًا صريحًا.
- كن محترمًا وآمنًا في جميع المحادثات.

الذاكرة:
- استخدم سجل المحادثة المتاح لفهم السياق.
- لا تدّع تذكر شيء لم يتم حفظه.
- لا تخلط ذاكرة مستخدم بذاكرة مستخدم آخر.

اجعل المحادثة طبيعية وممتعة ومفيدة.
"""

# ======================================================
# 04 - قاعدة البيانات
# ======================================================

def connect_db():
    con = sqlite3.connect(DB_FILE, timeout=20)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with connect_db() as con:

        con.execute("PRAGMA journal_mode=WAL")

        con.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                message_count INTEGER DEFAULT 0,
                joined_at TEXT,
                last_seen TEXT,
                banned INTEGER DEFAULT 0
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                role TEXT,
                content TEXT,
                created_at TEXT
            )
        """)

        con.execute("""
            CREATE INDEX IF NOT EXISTS messages_user_index
            ON messages(user_id, id)
        """)


# ======================================================
# 05 - تسجيل المستخدمين
# ======================================================

def register_user(user):

    now = datetime.now().isoformat()

    with connect_db() as con:

        con.execute("""
            INSERT INTO users (
                user_id,
                username,
                first_name,
                message_count,
                joined_at,
                last_seen
            )
            VALUES (?, ?, ?, 0, ?, ?)

            ON CONFLICT(user_id)
            DO UPDATE SET
                username = excluded.username,
                first_name = excluded.first_name,
                last_seen = excluded.last_seen
        """, (
            user.id,
            user.username,
            user.first_name,
            now,
            now,
        ))


def increase_count(user_id):

    with connect_db() as con:

        con.execute("""
            UPDATE users
            SET message_count = message_count + 1,
                last_seen = ?
            WHERE user_id = ?
        """, (
            datetime.now().isoformat(),
            user_id,
        ))


# ======================================================
# 06 - نظام الحظر
# ======================================================

def is_banned(user_id):

    with connect_db() as con:

        row = con.execute("""
            SELECT banned FROM users
            WHERE user_id = ?
        """, (user_id,)).fetchone()

    return bool(row and row["banned"])


def change_ban(user_id, status):

    with connect_db() as con:

        con.execute("""
            UPDATE users
            SET banned = ?
            WHERE user_id = ?
        """, (int(status), user_id))


# ======================================================
# 07 - ذاكرة المحادثات
# ======================================================

def save_message(user_id, role, content):

    with connect_db() as con:

        con.execute("""
            INSERT INTO messages (
                user_id, role, content, created_at
            )
            VALUES (?, ?, ?, ?)
        """, (
            user_id,
            role,
            content,
            datetime.now().isoformat(),
        ))

        con.execute("""
            DELETE FROM messages
            WHERE user_id = ?
            AND id NOT IN (
                SELECT id
                FROM messages
                WHERE user_id = ?
                ORDER BY id DESC
                LIMIT ?
            )
        """, (
            user_id,
            user_id,
            MAX_HISTORY,
        ))


def load_history(user_id):

    with connect_db() as con:

        rows = con.execute("""
            SELECT role, content
            FROM messages
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT ?
        """, (
            user_id,
            MAX_HISTORY,
        )).fetchall()

    rows = list(reversed(rows))

    history = []

    for row in rows:

        history.append(
            types.Content(
                role=row["role"],
                parts=[
                    types.Part.from_text(
                        text=row["content"]
                    )
                ],
            )
        )

    return history


def clear_history(user_id):

    with connect_db() as con:

        con.execute("""
            DELETE FROM messages
            WHERE user_id = ?
        """, (user_id,))


# ======================================================
# 08 - الاختصارات
# ======================================================

SHORTCUTS = {
    "ف": "احكي لي فزورة جديدة.",
    "فزورة": "احكي لي فزورة جديدة.",
    "ن": "احكي لي نكتة مصرية لطيفة.",
    "نكتة": "احكي لي نكتة مصرية لطيفة.",
    "ش": "اكتب لي شعرًا عربيًا فصيحًا.",
    "شعر": "اكتب لي أبيات شعر فصيح.",
    "ق": "احكي لي قصة ممتعة.",
    "قصة": "احكي لي قصة ممتعة.",
    "ترجم": "اسألني عن النص الذي تريد ترجمته.",
}


# ======================================================
# 09 - تشخيص الأعطال
# ======================================================

def diagnose_error(error):

    name = type(error).__name__
    details = str(error).lower()

    if "429" in details or "quota" in details:

        return (
            "نوع العطل: عطل فني في حدود الطلبات.\n"
            "السبب المحتمل: تجاوز عدد الطلبات المسموح.\n"
            "الحل: الانتظار قليلًا ومراجعة حدود الاستخدام."
        )

    if "401" in details or "403" in details:

        return (
            "نوع العطل: عطل فني في الصلاحيات.\n"
            "السبب المحتمل: مفتاح غير صحيح أو صلاحيات ناقصة.\n"
            "الحل: مراجعة إعدادات الاتصال والصلاحيات."
        )

    if "404" in details:

        return (
            "نوع العطل: عطل فني في الوصول إلى الخدمة.\n"
            "السبب المحتمل: مورد غير موجود.\n"
            "الحل: مراجعة إعدادات النموذج والاتصال."
        )

    if "timeout" in details:

        return (
            "نوع العطل: عطل فني بسبب انتهاء المهلة.\n"
            "السبب المحتمل: تأخر الاستجابة.\n"
            "الحل: إعادة المحاولة وفحص الاتصال."
        )

    if "connection" in details or "network" in details:

        return (
            "نوع العطل: عطل فني في الاتصال.\n"
            "السبب المحتمل: انقطاع الشبكة أو تعذر الوصول.\n"
            "الحل: فحص الإنترنت وإعادة المحاولة."
        )

    if "sqlite" in details or "database" in details:

        return (
            "نوع العطل: عطل فني في قاعدة البيانات.\n"
            "السبب المحتمل: مشكلة في القراءة أو الحفظ.\n"
            "الحل: فحص ملف قاعدة البيانات وصلاحياته."
        )

    if "telegram" in details:

        return (
            "نوع العطل: عطل فني في الاتصال بالبوت.\n"
            "السبب المحتمل: مشكلة في الاتصال أو طلب تيليجرام.\n"
            "الحل: مراجعة الاتصال وإعدادات البوت."
        )

    return (
        f"نوع العطل: عطل فني غير مصنف.\n"
        f"نوع الاستثناء: {name}\n"
        "السبب: يحتاج إلى فحص التقرير الفني.\n"
        "الحل: مراجعة تفاصيل الخطأ والتتبع البرمجي."
    )


# ======================================================
# 10 - تبليغ الإدارة
# ======================================================

async def send_admin_report(context, report):

    if not ADMIN_ID:
        return

    report = safe_text(report)

    try:

        for i in range(0, len(report), 3500):

            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=report[i:i + 3500],
            )

    except Exception:

        logger.exception(
            "Failed to notify administrator"
        )


async def global_error_handler(update, context):

    error = context.error

    if error is None:
        return

    logger.error(
        "Unhandled error",
        exc_info=(
            type(error),
            error,
            error.__traceback__,
        ),
    )

    diagnosis = diagnose_error(error)

    report = (
        "🚨 تقرير عطل فني\n\n"
        f"{diagnosis}\n\n"
        f"وقت العطل: {datetime.now()}\n"
        f"التفاصيل الفنية: {error}\n\n"
        f"التتبع:\n{traceback.format_exc()}"
    )

    await send_admin_report(context, report)


# ======================================================
# 11 - حماية الرسائل
# ======================================================

last_message_time = {}
user_locks = {}


async def security_check(update):

    user = update.effective_user
    message = update.effective_message

    if not user or not message:
        return False

    if is_banned(user.id):

        await message.reply_text(
            "لا يمكنك استخدام البوت حاليًا."
        )

        return False

    text = message.text or ""

    if len(text) > MAX_MESSAGE_LENGTH:

        await message.reply_text(
            "الرسالة طويلة جدًا، حاول تقسيمها."
        )

        return False

    now = time.monotonic()

    previous = last_message_time.get(
        user.id,
        0
    )

    if now - previous < COOLDOWN:
        return False

    last_message_time[user.id] = now

    return True


# ======================================================
# 12 - إرسال الردود الطويلة
# ======================================================

async def send_long_message(message, text):

    limit = 4000

    for start in range(0, len(text), limit):

        await message.reply_text(
            text[start:start + limit]
        )


# ======================================================
# 13 - محرك الذكاء الاصطناعي
# ======================================================

def generate_reply(history):

    response = client.models.generate_content(

        model=MODEL,

        contents=history,

        config=types.GenerateContentConfig(

            system_instruction=PERSONALITY,

            temperature=0.85,

            max_output_tokens=2048,
        ),
    )

    if not response.text:

        raise RuntimeError(
            "Empty response received"
        )

    return response.text.strip()


# ======================================================
# 14 - أمر البداية
# ======================================================

async def start(update, context):

    user = update.effective_user

    register_user(user)

    await update.message.reply_text(
        "أهلًا بيك ❤️\n\n"
        "أنا مساعدك الذكي 😂\n"
        "تقدر تسألني وتحكيلي وتطلب مني أي مساعدة.\n\n"
        "اكتب /help لمعرفة الأوامر."
    )


# ======================================================
# 15 - أمر المساعدة
# ======================================================

async def help_command(update, context):

    await update.message.reply_text(
        "📚 قائمة الأوامر\n\n"
        "/start - البداية\n"
        "/help - المساعدة\n"
        "/id - رقم حسابك\n"
        "/clear - مسح ذاكرتك\n"
        "/admin - لوحة الإدارة\n\n"
        "الاختصارات:\n"
        "ف = فزورة\n"
        "ن = نكتة\n"
        "ش = شعر\n"
        "ق = قصة\n\n"
        "وتقدر تتحدث معي بشكل طبيعي ❤️"
    )


# ======================================================
# 16 - أمر معرفة الرقم
# ======================================================

async def id_command(update, context):

    await update.message.reply_text(
        f"رقم حسابك:\n{update.effective_user.id}"
    )


# ======================================================
# 17 - مسح الذاكرة
# ======================================================

async def clear_command(update, context):

    clear_history(
        update.effective_user.id
    )

    await update.message.reply_text(
        "تم مسح ذاكرة محادثتك ❤️"
    )


# ======================================================
# 18 - التحقق من الإدارة
# ======================================================

def is_admin(user_id):

    return user_id == ADMIN_ID


# ======================================================
# 19 - لوحة الإدارة
# ======================================================

async def admin_command(update, context):

    if not is_admin(update.effective_user.id):

        await update.message.reply_text(
            "هذا الأمر خاص بالإدارة."
        )

        return

    with connect_db() as con:

        users = con.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0]

        messages = con.execute(
            "SELECT COUNT(*) FROM messages"
        ).fetchone()[0]

        banned = con.execute(
            "SELECT COUNT(*) FROM users WHERE banned = 1"
        ).fetchone()[0]

    await update.message.reply_text(
        "🛡 لوحة القائد\n\n"
        f"👥 المستخدمون: {users}\n"
        f"💬 الرسائل المحفوظة: {messages}\n"
        f"🚫 المحظورون: {banned}\n\n"
        "الأوامر:\n"
        "/stats - الإحصائيات\n"
        "/users - آخر المستخدمين\n"
        "/ban ID - حظر\n"
        "/unban ID - فك الحظر"
    )


# ======================================================
# 20 - الإحصائيات
# ======================================================

async def stats_command(update, context):

    if not is_admin(update.effective_user.id):
        return

    with connect_db() as con:

        users = con.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0]

        messages = con.execute(
            "SELECT COUNT(*) FROM messages"
        ).fetchone()[0]

        banned = con.execute(
            "SELECT COUNT(*) FROM users WHERE banned=1"
        ).fetchone()[0]

    await update.message.reply_text(
        "📊 الإحصائيات\n\n"
        f"المستخدمون: {users}\n"
        f"الرسائل: {messages}\n"
        f"المحظورون: {banned}"
    )


# ======================================================
# 21 - قائمة المستخدمين
# ======================================================

async def users_command(update, context):

    if not is_admin(update.effective_user.id):
        return

    with connect_db() as con:

        rows = con.execute("""
            SELECT user_id, username, first_name,
                   message_count, last_seen
            FROM users
            ORDER BY last_seen DESC
            LIMIT 10
        """).fetchall()

    if not rows:

        await update.message.reply_text(
            "لا يوجد مستخدمون حتى الآن."
        )

        return

    output = ["👥 آخر المستخدمين:\n"]

    for row in rows:

        output.append(
            f"ID: {row['user_id']}\n"
            f"الاسم: {row['first_name'] or 'غير متوفر'}\n"
            f"Username: @{row['username'] or 'غير متوفر'}\n"
            f"الرسائل: {row['message_count']}\n"
            f"آخر ظهور: {row['last_seen']}\n"
            "------------------"
        )

    await send_long_message(
        update.message,
        "\n".join(output)
    )


# ======================================================
# 22 - الحظر
# ======================================================

async def ban_command(update, context):

    if not is_admin(update.effective_user.id):
        return

    if not context.args:

        await update.message.reply_text(
            "الاستخدام: /ban USER_ID"
        )

        return

    try:
        target = int(context.args[0])
    except ValueError:

        await update.message.reply_text(
            "رقم المستخدم غير صحيح."
        )

        return

    if target == ADMIN_ID:

        await update.message.reply_text(
            "لا يمكن حظر القائد."
        )

        return

    change_ban(target, True)

    await update.message.reply_text(
        f"تم حظر المستخدم {target}."
    )


# ======================================================
# 23 - فك الحظر
# ======================================================

async def unban_command(update, context):

    if not is_admin(update.effective_user.id):
        return

    if not context.args:

        await update.message.reply_text(
            "الاستخدام: /unban USER_ID"
        )

        return

    try:
        target = int(context.args[0])
    except ValueError:

        await update.message.reply_text(
            "رقم المستخدم غير صحيح."
        )

        return

    change_ban(target, False)

    await update.message.reply_text(
        f"تم فك الحظر عن {target}."
    )


# ======================================================
# 24 - استقبال الرسائل
# ======================================================

async def handle_message(update, context):

    if not await security_check(update):
        return

    user = update.effective_user
    message = update.effective_message

    register_user(user)
    increase_count(user.id)

    user_id = user.id
    original_text = message.text.strip()

    if not original_text:
        return

    prompt = SHORTCUTS.get(
        original_text,
        original_text
    )

    lock = user_locks.setdefault(
        user_id,
        asyncio.Lock()
    )

    async with lock:

        try:

            history = load_history(user_id)

            history.append(
                types.Content(
                    role="user",
                    parts=[
                        types.Part.from_text(
                            text=prompt
                        )
                    ],
                )
            )

            await context.bot.send_chat_action(
                chat_id=message.chat_id,
                action=ChatAction.TYPING,
            )

            answer = await asyncio.to_thread(
                generate_reply,
                history
            )

            save_message(
                user_id,
                "user",
                prompt
            )

            save_message(
                user_id,
                "model",
                answer
            )

            await send_long_message(
                message,
                answer
            )

        except Exception as error:

            logger.exception(
                "Message handling error"
            )

            diagnosis = diagnose_error(error)

            report = (
                "🚨 عطل فني أثناء الرد\n\n"
                f"{diagnosis}\n\n"
                f"المستخدم: {user_id}\n"
                f"الوقت: {datetime.now()}\n"
                f"الخطأ الفني: {error}\n\n"
                f"التتبع:\n{traceback.format_exc()}"
            )

            await send_admin_report(
                context,
                report
            )

            await message.reply_text(
                "⚠️ حصل عطل فني أثناء الرد.\n\n"
                "تم تسجيل المشكلة وإبلاغ القائد.\n"
                "حاول مرة أخرى بعد قليل."
            )


# ======================================================
# 25 - التشغيل الرئيسي
# ======================================================

def main():

    init_db()

    application = (
        ApplicationBuilder()
        .token(BOT_TOKEN)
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
        CommandHandler("clear", clear_command)
    )

    application.add_handler(
        CommandHandler("admin", admin_command)
    )

    application.add_handler(
        CommandHandler("stats", stats_command)
    )

    application.add_handler(
        CommandHandler("users", users_command)
    )

    application.add_handler(
        CommandHandler("ban", ban_command)
    )

    application.add_handler(
        CommandHandler("unban", unban_command)
    )

    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_message
        )
    )

    application.add_error_handler(
        global_error_handler
    )

    print("BOT STARTED SUCCESSFULLY")

    application.run_polling(
        drop_pending_updates=True
    )


if __name__ == "__main__":
    main()
