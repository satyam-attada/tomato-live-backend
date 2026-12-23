import os
import time
import hmac
import hashlib
from decimal import Decimal
from fastapi import APIRouter, Request, Header, HTTPException
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from database import SessionLocal
from models import Order, PaymentEvent
from dispatch import lock_sqlite

router = APIRouter(prefix="/api/payments")

class PaymentData(BaseModel):
    order_id: str
    amount: Decimal

class PaymentInput(BaseModel):
    id: str
    type: str
    data: PaymentData

@router.post("/webhook")
async def webhook(request: Request, signature: str = Header(alias="X-Signature")):
    secret = os.getenv("PAYMENT_WEBHOOK_SECRET")
    if not secret:
        raise HTTPException(503, "Payment secret not configured")
    raw = await request.body()
    try:
        parts = dict(part.split("=", 1) for part in signature.split(","))
        timestamp = int(parts["t"])
        expected = hmac.new(secret.encode(), str(timestamp).encode() + b"." + raw, hashlib.sha256).hexdigest()
        if abs(time.time() - timestamp) > 300 or not hmac.compare_digest(expected, parts["v1"]):
            raise ValueError()
    except (ValueError, KeyError):
        raise HTTPException(401, "Invalid payment signature")

    try:
        event = PaymentInput.model_validate_json(raw)
    except ValidationError:
        raise HTTPException(422, "Invalid payment event")
    if event.type != "payment.succeeded":
        raise HTTPException(400, "Unsupported event")

    with SessionLocal() as db:
        lock_sqlite(db)
        order = db.scalar(select(Order).where(Order.id == event.data.order_id).with_for_update())
        if not order or order.total != event.data.amount:
            raise HTTPException(409, "Invalid order or payment amount")

        previous = db.get(PaymentEvent, event.id)
        if previous:
            if previous.order_id != order.id:
                raise HTTPException(409, "Conflicting event ID")
            return {"status": "duplicate_ignored"}

        if order.status == "CANCELLED" or order.is_paid:
            raise HTTPException(409, "Order cannot receive another payment")

        db.add(PaymentEvent(id=event.id, order_id=order.id))
        order.is_paid = True
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            previous = db.get(PaymentEvent, event.id)
            if previous and previous.order_id == event.data.order_id:
                return {"status": "duplicate_ignored"}
            raise HTTPException(409, "Conflicting payment event")
    return {"status": "payment_recorded"}