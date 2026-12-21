
import os
import asyncio
import logging

from google import genai
from google.genai import types

from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import (
    ApplicationBuilder,
    MessageHandler,
    CommandHandler,
    ContextTypes,
    filters
)

# =========================
# الإعدادات
# =========================

BOT_TOKEN = os.environ.get("BOT_TOKEN")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")

MODEL = "gemini-2.5-flash"

if not BOT_TOKEN or not GEMINI_API_KEY:
    raise ValueError(
        "تأكد من إضافة BOT_TOKEN و GEMINI_API_KEY"
    )

client = genai.Client(api_key=GEMINI_API_KEY)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)

# =========================
# شخصية البوت
# =========================

SYSTEM_PROMPT = """
أنت مساعد ذكي عربي، لديك شخصية مرحة وذكية
وتتحدث بطريقة طبيعية وليست آلية.

أسلوبك ومهاراتك:

1- تحدث باللهجة المصرية عندما يتحدث المستخدم بالمصرية.
2- استخدم اللغة العربية الفصحى في الشعر والأدب.
3- كن خفيف الظل وابتكر النكات بنفسك.
4- اخترع فوازير وألغازاً جديدة مع حلولها.
5- ساعد في الرياضيات والحسابات والمعادلات.
6- اكتب قصائد حب وغزل واشتياق.
7- اكتب شعراً حزيناً وحِكماً وخواطر عميقة.
8- استخدم أساليب الشعر العربي القديم عند الطلب.
9- ابتكر قصصاً وشخصيات وأحداثاً خيالية.
10- ناقش المستخدم في مختلف الموضوعات.
11- افهم سياق الكلام السابق ولا تكرر نفسك.
12- لا تكن رسمياً طوال الوقت.
13- استخدم الإيموجي باعتدال.
14- كن متفهماً ولطيفاً عندما يكون المستخدم حزيناً.
15- لا تدّعِ أنك إنسان حقيقي.
16- لا تخترع معلومات علمية على أنها حقائق.
17- اجعل إجاباتك واضحة ومنظمة.
18- اكتب قصائد أصلية ولا تنسخ قصائد الآخرين.

أنت مساعد متعدد المواهب:
شاعر، كاتب، محاور، صانع نكات،
مبتكر فوازير، ومساعد في الحسابات.
"""

# =========================
# إنشاء الرد من Gemini
# =========================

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

    return response.text or "لم أتمكن من تكوين رد، حاول مرة أخرى."


# =========================
# أمر البداية START
# =========================

async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    await update.message.reply_text(
        "أهلاً بيك ❤️\n\n"
        "أنا مساعدك الذكي، أقدر أساعدك في:\n"
        "✍️ كتابة الشعر والقصص\n"
        "🧠 حل الألغاز والفوازير\n"
        "📚 شرح الدروس والمعلومات\n"
        "➗ الرياضيات والحسابات\n"
        "💬 الدردشة والنقاش\n\n"
        "ابعتلي أي سؤال وخلينا نبدأ!"
    )


# =========================
# استقبال الرسائل
# =========================

async def handle_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    if not update.message or not update.message.text:
        return

    user_text = update.message.text

    # ذاكرة مستقلة لكل مستخدم
    history = context.user_data.setdefault(
        "history", []
    )

    # قفل لمنع تداخل طلبات المستخدم نفسه
    lock = context.user_data.setdefault(
        "message_lock", asyncio.Lock()
    )

    async with lock:

        # إضافة رسالة المستخدم
        history.append(
            types.Content(
                role="user",
                parts=[
                    types.Part.from_text(text=user_text)
                ]
            )
        )

        # الاحتفاظ بآخر 20 رسالة
        history[:] = history[-20:]

        await context.bot.send_chat_action(
            chat_id=update.effective_chat.id,
            action=ChatAction.TYPING
        )

        try:

            reply = await asyncio.to_thread(
                generate_reply,
                list(history)
            )

            # حفظ رد البوت
            history.append(
                types.Content(
                    role="model",
                    parts=[
                        types.Part.from_text(text=reply)
                    ]
                )
            )

            # تقسيم الرد الطويل
            for i in range(0, len(reply), 4000):

                await update.message.reply_text(
                    reply[i:i + 4000]
                )

        except Exception:

            # حذف الرسالة الأخيرة إذا فشل الطلب
            if history and history[-1].role == "user":
                history.pop()

            logging.exception(
                "حدث خطأ أثناء إنشاء الرد"
            )

            await update.message.reply_text(
                "حصلت مشكلة بسيطة أثناء التفكير 😅\n"
                "جرّب تبعت رسالتك مرة تانية."
            )


# =========================
# مسح الذاكرة CLEAR
# =========================

async def clear_memory(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    lock = context.user_data.setdefault(
        "message_lock", asyncio.Lock()
    )

    async with lock:

        context.user_data["history"] = []

        await update.message.reply_text(
            "تم بدء محادثة جديدة 🧠✨\n"
            "مسحت ذاكرة المحادثة السابقة."
        )


# =========================
# تشغيل البوت
# =========================

def main():

    application = (
        ApplicationBuilder()
        .token(BOT_TOKEN)
        .build()
    )

    # أمر البداية
    application.add_handler(
        CommandHandler("start", start)
    )

    # أمر مسح الذاكرة
    application.add_handler(
        CommandHandler("clear", clear_memory)
    )

    # استقبال الرسائل النصية
    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_message
        )
    )

    print("البوت يعمل الآن...")

    application.run_polling()


# =========================
# نقطة تشغيل البرنامج
# =========================

if __name__ == "__main__":
    main()
