from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from database import SessionLocal
from models import Actor, Order, RiderOffer, Assignment
from auth import current_actor
from dispatch import lock_sqlite
from worker import enqueue, wake_waiting

router = APIRouter(prefix="/api/orders")

class OrderInput(BaseModel):
    customer_id: str | None = None
    restaurant_id: str
    total: Decimal = Field(gt=0, max_digits=12, decimal_places=2)

class StatusInput(BaseModel):
    status: Literal["ACCEPTED", "READY", "PICKED_UP", "DELIVERED", "CANCELLED"]


def order_json(order, assignment=None):
    return {"id": order.id, "status": order.status, "total": float(order.total), "rider_id": assignment.rider_id if assignment else None}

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
        return order_json(order, db.get(Assignment, order.id))

@router.get("/{order_id}")
def get_order(order_id: str, actor: Actor = Depends(current_actor)):
    with SessionLocal() as db:
        order = db.get(Order, order_id)
        if not order:
            raise HTTPException(404, "Order not found")
        assignment = db.get(Assignment, order_id)
        rider_id = assignment.rider_id if assignment else None
        if actor.role != "admin" and actor.id not in (order.customer_id, order.restaurant_id, rider_id):
            raise HTTPException(403, "Access denied")
        return order_json(order, assignment)

@router.post("/{order_id}/status")
def change_status(order_id: str, data: StatusInput, actor: Actor = Depends(current_actor)):
    with SessionLocal() as db:
        lock_sqlite(db)
        order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
        if not order:
            raise HTTPException(404, "Order not found")
        assignment = db.get(Assignment, order_id)
        if data.status in ("PICKED_UP", "DELIVERED"):
            if not assignment or actor.role != "rider" or actor.id != assignment.rider_id:
                raise HTTPException(403, "Assigned rider required")
        elif actor.role != "admin" and actor.id != order.restaurant_id:
            if not (actor.id == order.customer_id and data.status == "CANCELLED"):
                raise HTTPException(403, "Access denied")
        allowed = {"PLACED": {"ACCEPTED", "CANCELLED"}, "ACCEPTED": {"READY", "CANCELLED"}, "READY": {"PICKED_UP", "CANCELLED"}, "PICKED_UP": {"DELIVERED"}}
        if data.status not in allowed.get(order.status, set()):
            raise HTTPException(409, "Illegal status transition")
        if data.status == "ACCEPTED" and not order.is_paid:
            raise HTTPException(409, "Payment required")
        order.status = data.status
        if data.status == "CANCELLED":
            db.execute(update(RiderOffer).where(RiderOffer.order_id == order_id, RiderOffer.state == "PENDING").values(state="CANCELLED"))
        db.commit()
        if data.status == "READY":
            enqueue(order_id)
        if data.status in ("CANCELLED", "DELIVERED"):
            wake_waiting()
        return order_json(order, assignment)