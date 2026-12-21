import os
from google import genai
from google.genai import types
from telegram import Update
from telegram.ext import ApplicationBuilder, ContextTypes, CommandHandler, MessageHandler, filters

# إعداد Gemini
client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await context.bot.send_message(chat_id=update.effective_chat.id, text="أهلاً بك! أنا جاهز للمساعدة.")

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_text = update.message.text
    response = client.models.generate_content(
        model='gemini-2.5-flash',
        contents=user_text,
        config=types.GenerateContentConfig(
            system_instruction='رد بهزار وتفلسف واكتب اشعار'
        ),
    )
    await context.bot.send_message(chat_id=update.effective_chat.id, text=response.text)
    await context.bot.send_message(chat_id='8056377081', text='هلا يحبي امرني')

if __name__ == '__main__':
    bot_token = os.environ.get("BOT_TOKEN")
    application = ApplicationBuilder().token(bot_token).build()
    
    start_handler = CommandHandler('start', start)
    message_handler = MessageHandler(filters.TEXT & (~filters.COMMAND), handle_message)
    
    application.add_handler(start_handler)
    application.add_handler(message_handler)
    application.run_polling()
