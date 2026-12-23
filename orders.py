from decimal import Decimal
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from database import SessionLocal
from models import Order

router = APIRouter(prefix="/api/orders")

class OrderInput(BaseModel):
    customer_id: str
    restaurant_id: str
    total: Decimal = Field(gt=0, max_digits=12, decimal_places=2)


def order_json(order):
    return {"id": order.id, "status": order.status, "total": float(order.total)}


@router.post("")
def create_order(data: OrderInput, key: str = Header(alias="Idempotency-Key", min_length=1, max_length=255)):
    with SessionLocal() as db:
        order = Order(customer_id=data.customer_id, restaurant_id=data.restaurant_id, total=data.total, idempotency_key=key)
        db.add(order)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            order = db.scalar(select(Order).where(Order.customer_id == data.customer_id, Order.idempotency_key == key))
            if order is None:
                raise
            if order.restaurant_id != data.restaurant_id or order.total != data.total:
                raise HTTPException(409, "Idempotency key already used for another order")
        return order_json(order)


@router.get("/{order_id}")
def get_order(order_id: str):
    with SessionLocal() as db:
        order = db.get(Order, order_id)
        if order is None:
            raise HTTPException(404, "Order not found")
        return order_json(order)