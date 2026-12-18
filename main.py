import asyncio
import json
import os
from contextlib import asynccontextmanager

from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command
from aiogram.types import LabeledPrice, PreCheckoutQuery
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import firebase_admin
from firebase_admin import credentials, firestore

BOT_TOKEN = os.getenv("BOT_TOKEN", "ВАШ_ТОКЕН_БОТА")

cred = credentials.Certificate("firebase-key.json")
firebase_admin.initialize_app(cred)
db = firestore.client()

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

TARIFFS = {
    "time_5": {
        "title": "Время отправления",
        "desc": "Точное время отправки письма до секунды",
        "stars": 5
    },
    "time_meta_10": {
        "title": "Время + статус аккаунта",
        "desc": "Время отправки, наличие Premium и язык приложения",
        "stars": 10
    },
    "letter_25": {
        "title": "Открыть букву имени",
        "desc": "Открывает 1-ю или следующую букву имени отправителя",
        "stars": 25
    },
    "full_100": {
        "title": "Полное раскрытие",
        "desc": "Полное имя, @username и Telegram ID отправителя",
        "stars": 100
    },
}

@dp.message(Command("paysupport"))
async def cmd_paysupport(message: types.Message):
    await message.answer(
        "🛠 <b>Поддержка по вопросам оплаты</b>\n\n"
        "Если оплата прошла, но подсказка не открылась, напишите в поддержку с указанием времени платежа.",
        parse_mode="HTML"
    )

@dp.message(Command("terms"))
async def cmd_terms(message: types.Message):
    await message.answer(
        "📄 <b>Условия использования и возврата</b>\n\n"
        "1. Оплата через Telegram Stars открывает цифровую подсказку об отправителе сообщения.\n"
        "2. После открытия подсказки услуга считается оказанной в полном объёме, возврат средств не производится.\n"
        "3. Отправляя сообщение через бота, пользователь соглашается с возможностью раскрытия данных при покупке соответствующей подсказки.",
        parse_mode="HTML"
    )

@dp.pre_checkout_query()
async def process_pre_checkout(query: PreCheckoutQuery):
    await bot.answer_pre_checkout_query(query.id, ok=True)

@dp.message(F.successful_payment)
async def process_successful_payment(message: types.Message):
    payload = json.loads(message.successful_payment.invoice_payload)
    msg_id = payload["msg_id"]
    tariff = payload["tariff"]

    doc_ref = db.collection("messages").document(msg_id)
    doc = doc_ref.get()

    if doc.exists:
        data = doc.to_dict()
        updates = {}
        if tariff == "time_5":
            updates["unlockedTime"] = True
        elif tariff == "time_meta_10":
            updates["unlockedTime"] = True
            updates["unlockedMeta"] = True
        elif tariff == "letter_25":
            current_letters = data.get("revealedLetters", 0)
            updates["revealedLetters"] = current_letters + 1
        elif tariff == "full_100":
            updates["unlockedFull"] = True

        doc_ref.update(updates)

    await message.answer("✅ Оплата прошла! Подсказка уже открыта в приложении «Тайный Санта» 🎄")

@asynccontextmanager
async def lifespan(app: FastAPI):
    polling_task = asyncio.create_task(dp.start_polling(bot))
    yield
    polling_task.cancel()

app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

class InvoiceRequest(BaseModel):
    msg_id: str
    tariff: str

@app.get("/")
async def healthcheck():
    return {"status": "ok"}

@app.post("/create-stars-invoice")
async def create_stars_invoice(req: InvoiceRequest):
    if req.tariff not in TARIFFS:
        raise HTTPException(status_code=400, detail="Неверный тариф")

    t = TARIFFS[req.tariff]
    payload = json.dumps({"msg_id": req.msg_id, "tariff": req.tariff})

    invoice_link = await bot.create_invoice_link(
        title=t["title"],
        description=t["desc"],
        payload=payload,
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label=t["title"], amount=t["stars"])]
    )
    return {"invoice_link": invoice_link}

