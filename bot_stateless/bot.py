import asyncio
import os
import sys
from aiogram import Bot, Dispatcher, types
from aiogram.filters import CommandStart
from openai import AsyncOpenAI

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

if not TELEGRAM_TOKEN or not OPENAI_API_KEY:
    print("Ошибка: Необходимо задать TELEGRAM_TOKEN и OPENAI_API_KEY в окружении.")
    sys.exit(1)

bot = Bot(token=TELEGRAM_TOKEN)
dp = Dispatcher()
client = AsyncOpenAI(api_key=OPENAI_API_KEY)

@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    await message.answer(
        "Привет! Я бот на базе OpenAI без памяти. Задай мне любой вопрос, "
        "но учти, что я не запоминаю контекст диалога."
    )

@dp.message()
async def handle_message(message: types.Message):
    try:
        response = await client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[
                {"role": "system", "content": "Ты полезный и вежливый AI-ассистент."},
                {"role": "user", "content": message.text}
            ]
        )
        answer = response.choices[0].message.content
        await message.answer(answer)
    except Exception as e:
        await message.answer(f"Произошла ошибка при запросе к OpenAI: {e}")

async def main():
    print("Запуск бота без памяти...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
