import time
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import update, select, func
from database import SessionLocal
from models import Actor, Order, RiderOffer, Assignment
from auth import current_actor
from dispatch import lock_sqlite
from worker import wake_waiting

router = APIRouter(prefix="/api/riders")

class LocationInput(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


def check_rider(actor, rider_id):
    if actor.role != "rider" or actor.id != rider_id:
        raise HTTPException(403, "Rider access required")

@router.post("/{rider_id}/location")
def update_location(rider_id: str, data: LocationInput, actor: Actor = Depends(current_actor)):
    check_rider(actor, rider_id)
    with SessionLocal() as db:
        db.execute(update(Actor).where(Actor.id == rider_id).values(latitude=data.lat, longitude=data.lng, last_seen=time.time()))
        db.commit()
    wake_waiting()
    return {"status": "location_updated"}

@router.get("/{rider_id}/offers")
def get_offers(rider_id: str, actor: Actor = Depends(current_actor)):
    check_rider(actor, rider_id)
    with SessionLocal() as db:
        offers = db.scalars(select(RiderOffer).where(RiderOffer.rider_id == rider_id, RiderOffer.state == "PENDING", RiderOffer.expires_at > time.time())).all()
        return {"offers": [{"offer_id": o.id, "order_id": o.order_id} for o in offers]}

@router.post("/{rider_id}/offers/{offer_id}/accept")
def accept_offer(rider_id: str, offer_id: str, actor: Actor = Depends(current_actor)):
    check_rider(actor, rider_id)
    with SessionLocal() as db:
        lock_sqlite(db)
        offer = db.get(RiderOffer, offer_id)
        if not offer or offer.rider_id != rider_id:
            raise HTTPException(404, "Offer not found")
        order = db.scalar(select(Order).where(Order.id == offer.order_id).with_for_update())
        db.refresh(offer)
        assignment = db.get(Assignment, order.id)
        if assignment:
            if assignment.offer_id == offer_id:
                return {"status": "assigned", "order_id": order.id, "rider_id": rider_id}
            raise HTTPException(409, "Order already assigned")
        if order.status != "READY" or offer.state != "PENDING" or offer.expires_at <= time.time():
            raise HTTPException(409, "Offer expired or unavailable")
        rider = db.scalar(select(Actor).where(Actor.id == rider_id).with_for_update())
        count = db.scalar(select(func.count()).select_from(Assignment).join(Order, Assignment.order_id == Order.id).where(Assignment.rider_id == rider_id, Order.status.in_(["READY", "PICKED_UP"])))
        if count >= rider.capacity or not rider.last_seen or time.time() - rider.last_seen >= 60:
            raise HTTPException(409, "Rider unavailable")
        db.add(Assignment(order_id=order.id, rider_id=rider_id, offer_id=offer_id))
        offer.state = "ACCEPTED"
        db.commit()
        return {"status": "assigned", "order_id": order.id, "rider_id": rider_id}