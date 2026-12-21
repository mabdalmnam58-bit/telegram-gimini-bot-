
import os
import asyncio
import logging
import sqlite3

from datetime import datetime, timezone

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

# =====================================
# 1. الإعدادات
# =====================================

BOT_TOKEN = os.environ.get("BOT_TOKEN")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")

MODEL = "gemini-2.5-flash"
DATABASE = "assistant_memory.db"

if not BOT_TOKEN or not GEMINI_API_KEY:
    raise ValueError(
        "يرجى إضافة BOT_TOKEN و GEMINI_API_KEY"
    )

client = genai.Client(
    api_key=GEMINI_API_KEY
)

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO
)

logger = logging.getLogger(__name__)


# =====================================
# 2. شخصية الذكاء الاصطناعي
# =====================================

SYSTEM_PROMPT = """
أنت مساعد ذكاء اصطناعي عربي متطور.

شخصيتك:
ذكي، ودود، مرح، سريع الفهم، طبيعي في الحوار.

طريقة التعامل:

1. تحدث بالمصرية عندما يتحدث المستخدم بالمصرية.
2. تحدث بالفصحى عندما يطلب المستخدم ذلك.
3. افهم سياق المحادثة السابقة.
4. لا تكرر الإجابات دون داعٍ.
5. اشرح المعلومات بطريقة سهلة ومنظمة.
6. ساعد في البرمجة وشرح الأكواد.
7. ساعد في الرياضيات والمعادلات.
8. اكتب الشعر العربي الأصيل.
9. اكتب القصص والروايات.
10. ابتكر الألغاز والفوازير.
11. ساعد في الترجمة وتعلم اللغات.
12. ناقش الأفكار والموضوعات المختلفة.
13. كن مبدعاً في الكتابة.
14. استخدم الإيموجي باعتدال.
15. لا تخترع المعلومات.
16. اعترف عندما لا تعرف الإجابة.
17. لا تدّعِ أنك إنسان.
18. احترم خصوصية المستخدم.
19. لا تكشف مفاتيح API أو المعلومات السرية.
20. اجعل إجاباتك مفيدة وواضحة.

كن مساعداً متعدد المواهب،
واجعل كل محادثة طبيعية ومفيدة.
"""


# =====================================
# 3. قاعدة البيانات
# =====================================

def init_database():

    connection = sqlite3.connect(DATABASE)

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
    connection.close()

    logger.info("قاعدة البيانات جاهزة")


# =====================================
# 4. تحميل ذاكرة المستخدم
# =====================================

def load_memory(user_id):

    connection = sqlite3.connect(DATABASE)

    rows = connection.execute(
        """
        SELECT role, content
        FROM messages
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT 20
        """,
        (user_id,)
    ).fetchall()

    connection.close()

    rows.reverse()

    history = []

    for role, content in rows:

        history.append(
            types.Content(
                role=role,
                parts=[
                    types.Part.from_text(
                        text=content
                    )
                ]
            )
        )

    return history


# =====================================
# 5. حفظ المحادثة
# =====================================

def save_memory(user_id, user_text, bot_reply):

    connection = sqlite3.connect(DATABASE)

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

    connection.commit()
    connection.close()


# =====================================
# 6. مسح الذاكرة
# =====================================

def delete_memory(user_id):

    connection = sqlite3.connect(DATABASE)

    connection.execute(
        "DELETE FROM messages WHERE user_id = ?",
        (user_id,)
    )

    connection.commit()
    connection.close()


# =====================================
# 7. إنشاء الإجابة من Gemini
# =====================================

def generate_reply(history):

    response = client.models.generate_content(
        model=MODEL,

        contents=history,

        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            temperature=0.9,
            max_output_tokens=2048
        )
    )

    if not response.text:
        raise RuntimeError(
            "لم يرجع Gemini إجابة نصية."
        )

    return response.text


# =====================================
# 8. أمر البداية
# =====================================

async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    await update.message.reply_text(
        "أهلاً بيك ❤️\n\n"
        "أنا مساعدك الذكي.\n"
        "موجود لمساعدتك في أي وقت.\n\n"

        "🧠 الذكاء الاصطناعي\n"
        "✍️ الشعر والكتابة\n"
        "📚 المعلومات والتعلم\n"
        "💻 البرمجة والأكواد\n"
        "➗ الرياضيات\n"
        "🎭 القصص والإبداع\n\n"

        "اكتب أي حاجة تحب تسأل عنها!\n\n"

        "اكتب /help لمعرفة الأوامر."
    )


# =====================================
# 9. أمر المساعدة
# =====================================

async def help_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    await update.message.reply_text(
        "📚 قائمة الأوامر:\n\n"
        "/start - بدء المحادثة\n"
        "/help - المساعدة\n"
        "/clear - مسح الذاكرة\n\n"
        "يمكنك إرسال أي رسالة عادية "
        "للتحدث مع الذكاء الاصطناعي."
    )


# =====================================
# 10. استقبال الرسائل
# =====================================

async def handle_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    if not update.message:
        return

    if not update.message.text:
        return

    user_id = update.effective_user.id

    user_text = update.message.text

    # قفل مستقل لكل مستخدم
    lock = context.user_data.setdefault(
        "message_lock",
        asyncio.Lock()
    )

    async with lock:

        try:

            # تحميل الذاكرة السابقة
            history = await asyncio.to_thread(
                load_memory,
                user_id
            )

            # إضافة الرسالة الحالية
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

            # إظهار الكتابة
            await context.bot.send_chat_action(
                chat_id=update.effective_chat.id,
                action=ChatAction.TYPING
            )

            # إرسال الطلب إلى Gemini
            reply = await asyncio.to_thread(
                generate_reply,
                history
            )

            # حفظ المحادثة في قاعدة البيانات
            await asyncio.to_thread(
                save_memory,
                user_id,
                user_text,
                reply
            )

            # إرسال الإجابة
            for i in range(0, len(reply), 4000):

                await update.message.reply_text(
                    reply[i:i + 4000]
                )

        except Exception as error:

            logger.exception(
                "حدث خطأ أثناء معالجة الرسالة"
            )

            error_name = type(error).__name__

            error_details = (
                str(error)
                or "لا توجد تفاصيل إضافية"
            )

            await update.message.reply_text(
                "⚠️ حصلت مشكلة أثناء معالجة طلبك.\n\n"
                f"نوع الخطأ: {error_name}\n\n"
                f"التفاصيل:\n{error_details[:1200]}\n\n"
                "راجع سجل التشغيل لمعرفة التفاصيل."
            )


# =====================================
# 11. مسح ذاكرة المستخدم
# =====================================

async def clear_memory(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    user_id = update.effective_user.id

    lock = context.user_data.setdefault(
        "message_lock",
        asyncio.Lock()
    )

    async with lock:

        await asyncio.to_thread(
            delete_memory,
            user_id
        )

        await update.message.reply_text(
            "تم مسح ذاكرة محادثاتك بنجاح 🧠\n\n"
            "يمكننا الآن بدء محادثة جديدة."
        )


# =====================================
# 12. معالجة الأخطاء العامة
# =====================================

async def error_handler(
    update: object,
    context: ContextTypes.DEFAULT_TYPE
):

    logger.error(
        "حدث خطأ أثناء معالجة تحديث تيليجرام",
        exc_info=context.error
    )


# =====================================
# 13. تشغيل التطبيق
# =====================================

def main():

    # إنشاء قاعدة البيانات
    init_database()

    # إنشاء تطبيق تيليجرام
    application = (
        ApplicationBuilder()
        .token(BOT_TOKEN)
        .concurrent_updates(True)
        .build()
    )

    # تسجيل الأوامر
    application.add_handler(
        CommandHandler("start", start)
    )

    application.add_handler(
        CommandHandler("help", help_command)
    )

    application.add_handler(
        CommandHandler("clear", clear_memory)
    )

    # استقبال الرسائل
    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_message
        )
    )

    # تسجيل معالج الأخطاء
    application.add_error_handler(
        error_handler
    )

    print("============================")
    print("AI ASSISTANT IS RUNNING")
    print("MODEL:", MODEL)
    print("DATABASE:", DATABASE)
    print("============================")

    # تشغيل البوت
    application.run_polling()


# =====================================
# 14. نقطة بداية البرنامج
# =====================================

if __name__ == "__main__":
    main()
