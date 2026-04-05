import asyncio
import os
import sys
import json
from collections import deque
from aiogram import Bot, Dispatcher, types
from aiogram.filters import CommandStart, Command
from openai import AsyncOpenAI
import aiosqlite
from pydantic import BaseModel

class BotResponse(BaseModel):
    thesis: str
    message: str

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

if not TELEGRAM_TOKEN or not OPENAI_API_KEY:
    print("Ошибка: Необходимо задать TELEGRAM_TOKEN и OPENAI_API_KEY в окружении.")
    sys.exit(1)

MEMORY_LIMIT = int(os.getenv("MEMORY_LIMIT", "10"))

bot = Bot(token=TELEGRAM_TOKEN)
dp = Dispatcher()
client = AsyncOpenAI(api_key=OPENAI_API_KEY)

DB_PATH = "data/memory.db"

async def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute('''
            CREATE TABLE IF NOT EXISTS user_theses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                thesis TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        await db.commit()

user_memory = {}

async def load_past_theses_to_memory(user_id):
    queue = deque(maxlen=MEMORY_LIMIT)
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute('SELECT thesis FROM user_theses WHERE user_id = ? ORDER BY id DESC LIMIT 10', (user_id,)) as cursor:
            rows = await cursor.fetchall()
            if rows:
                theses_list = [r[0] for r in reversed(rows)]
                theses_text = "Вспомненный контекст (тезисы) из прошлых бесед с этим пользователем:\n" + "\n".join(f"- {t}" for t in theses_list)
                queue.append({"role": "system", "content": theses_text})
    
    user_memory[user_id] = queue

@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    user_id = message.from_user.id
    await load_past_theses_to_memory(user_id)
    await message.answer(
        "Привет! Я бот с контекстной памятью. "
        f"Я буду помнить последние {MEMORY_LIMIT} реплик из текущей беседы, а также подгрузил контекст из наших самых последних разговоров.\n"
        "Чтобы начать диалог с чистого листа, введи команду /reset"
    )

@dp.message(Command("reset"))
async def cmd_reset(message: types.Message):
    user_id = message.from_user.id
    await load_past_theses_to_memory(user_id)
    await message.answer("Текущая короткая память очищена! Как базовый контекст я оставил только главные тезисы из нашего прошлого.")

@dp.message()
async def handle_message(message: types.Message):
    user_id = message.from_user.id
    
    if user_id not in user_memory:
        await load_past_theses_to_memory(user_id)
        
    user_memory[user_id].append({"role": "user", "content": message.text})
    
    messages_payload = [
        {
            "role": "system", 
            "content": (
                "Ты полезный AI-ассистент, который общается с пользователем и помнит контекст диалога. "
                "Твоя задача — не только дать ответ, но и составить 'thesis' (краткий тезис-выжимку) "
                "ИСКЛЮЧИТЕЛЬНО из последней пары запрос-ответ (текущий запрос и этот твой ответ на него). "
                "Тезис должен помочь в будущем вспомнить суть именно этой реплики."
            )
        }
    ]
    messages_payload.extend(list(user_memory[user_id]))
    
    try:
        # beta.chat.completions.parse гарантирует 100% совпадение с Pydantic-моделью
        response = await client.beta.chat.completions.parse(
            model="gpt-4o-mini", # Важно: функция Structured Outputs работает в gpt-4o / gpt-4o-mini
            messages=messages_payload,
            response_format=BotResponse
        )
        
        parsed_data = response.choices[0].message.parsed
        if parsed_data is None:
            raise ValueError("Не удалось получить структурированный ответ от модели")
            
        thesis = parsed_data.thesis
        answer_message = parsed_data.message
        
        # Выводим логи в консоль докера (flush чтобы сразу появилось)
        print(f"\n[User: {user_id}] ТЕЗИС ТЕКУЩЕЙ РЕПЛИКИ:")
        print(f" - {thesis}")
        print("----------------------------------------", flush=True)
        
        # Сохраняем тезис в БД (теперь модель гарантированно возвращает строку, пустую или нет)
        if thesis.strip():
            async with aiosqlite.connect(DB_PATH) as db:
                await db.execute('INSERT INTO user_theses (user_id, thesis) VALUES (?, ?)', (user_id, thesis.strip()))
                await db.commit()
        
        # Добавляем в память только текстовый ответ (чтобы не перегружать контекст json-тегами)
        user_memory[user_id].append({"role": "assistant", "content": answer_message})
        
        # Отправляем сообщение человеку (без тезисов)
        await message.answer(answer_message)
    except Exception as e:
        if user_memory[user_id]:
            user_memory[user_id].pop()
        await message.answer(f"Произошла ошибка при запросе к OpenAI: {e}")

async def main():
    print("Инициализация базы данных SQLite...")
    await init_db()
    print("Запуск бота с короткой памятью и БД SQLite...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
