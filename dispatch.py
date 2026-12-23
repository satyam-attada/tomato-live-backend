import math
import time
from collections import Counter
from sqlalchemy import select, text
from database import SessionLocal
from models import Actor, Order, RiderOffer, Assignment


def distance_km(lat1, lng1, lat2, lng2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2-p1)/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(math.radians(lng2-lng1)/2)**2
    return 6371 * 2 * math.asin(math.sqrt(min(1, a)))


def lock_sqlite(db):
    if db.bind.dialect.name == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))


def dispatch_order(order_id):
    with SessionLocal() as db:
        lock_sqlite(db)
        order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
        if not order or order.status != "READY" or db.get(Assignment, order_id):
            return None
        now = time.time()
        offers = db.scalars(select(RiderOffer).where(RiderOffer.order_id == order_id)).all()
        for offer in offers:
            if offer.state == "PENDING":
                if offer.expires_at > now:
                    return offer.expires_at - now
                offer.state = "EXPIRED"
        db.flush()
        tried = {offer.rider_id for offer in offers}
        restaurant = db.get(Actor, order.restaurant_id)
        if not restaurant or restaurant.latitude is None or restaurant.longitude is None:
            db.commit()
            return None
        counts = Counter(db.scalars(select(Assignment.rider_id).join(Order, Assignment.order_id == Order.id).where(Order.status.in_(["READY", "PICKED_UP"]))).all())
        pending = Counter(db.scalars(select(RiderOffer.rider_id).where(RiderOffer.state == "PENDING", RiderOffer.expires_at > now)).all())
        riders = db.scalars(select(Actor).where(Actor.role == "rider", Actor.last_seen > now-60)).all()
        candidates = []
        for rider in riders:
            if rider.id in tried or counts[rider.id] + pending[rider.id] >= rider.capacity or rider.latitude is None or rider.longitude is None:
                continue
            distance = distance_km(restaurant.latitude, restaurant.longitude, rider.latitude, rider.longitude)
            if distance <= 10:
                candidates.append((distance, rider.id))
        if not candidates:
            db.commit()
            return 0
        _, rider_id = min(candidates)
        db.add(RiderOffer(order_id=order_id, rider_id=rider_id, expires_at=now+30))
        db.commit()
        return 30