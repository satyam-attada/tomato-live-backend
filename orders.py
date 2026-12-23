from decimal import Decimal
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from database import SessionLocal
from models import Actor, Order
from auth import current_actor

router = APIRouter(prefix="/api/orders")

class OrderInput(BaseModel):
    customer_id: str | None = None
    restaurant_id: str
    total: Decimal = Field(gt=0, max_digits=12, decimal_places=2)


def order_json(order):
    return {"id": order.id, "status": order.status, "total": float(order.total)}


@router.post("")
def create_order(data: OrderInput, key: str = Header(alias="Idempotency-Key", min_length=1, max_length=255), actor: Actor = Depends(current_actor)):
    if actor.role != "customer" or data.customer_id not in (None, actor.id):
        raise HTTPException(403, "Customer access required")
    with SessionLocal() as db:
        restaurant = db.get(Actor, data.restaurant_id)
        if not restaurant or restaurant.role != "restaurant":
            raise HTTPException(404, "Restaurant not found")
        order = Order(customer_id=actor.id, restaurant_id=data.restaurant_id, total=data.total, idempotency_key=key)
        db.add(order)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            order = db.scalar(select(Order).where(Order.customer_id == actor.id, Order.idempotency_key == key))
            if order is None:
                raise
            if order.restaurant_id != data.restaurant_id or order.total != data.total:
                raise HTTPException(409, "Idempotency key already used")
        return order_json(order)


@router.get("/{order_id}")
def get_order(order_id: str, actor: Actor = Depends(current_actor)):
    with SessionLocal() as db:
        order = db.get(Order, order_id)
        if order is None:
            raise HTTPException(404, "Order not found")
        if actor.role != "admin" and actor.id not in (order.customer_id, order.restaurant_id):
            raise HTTPException(403, "Access denied")
        return order_json(order)