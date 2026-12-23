import asyncio
import json
import time
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from database import SessionLocal
from models import Actor, Order, Assignment
from auth import current_actor
from dispatch import distance_km

router = APIRouter(prefix="/api/orders")


def tracking_snapshot(order_id):
    with SessionLocal() as db:
        order = db.get(Order, order_id)
        if not order:
            return None
        assignment = db.get(Assignment, order_id)
        rider = db.get(Actor, assignment.rider_id) if assignment else None
        location = None
        eta = None
        online = False
        if rider and rider.latitude is not None and rider.longitude is not None:
            location = {"lat": rider.latitude, "lng": rider.longitude}
            online = bool(rider.last_seen and time.time() - rider.last_seen < 60)
            destination_id = order.restaurant_id if order.status == "READY" else order.customer_id
            destination = db.get(Actor, destination_id)
            if online and destination and destination.latitude is not None and destination.longitude is not None:
                km = distance_km(rider.latitude, rider.longitude, destination.latitude, destination.longitude)
                eta = max(60, round(km / 25 * 3600))
        if order.status == "DELIVERED":
            eta = 0
        return {"order_id": order.id, "status": order.status, "rider_id": rider.id if rider else None, "location": location, "eta_seconds": eta, "rider_online": online}

@router.get("/{order_id}/track")
async def track(order_id: str, request: Request, actor: Actor = Depends(current_actor)):
    with SessionLocal() as db:
        order = db.get(Order, order_id)
        if not order:
            raise HTTPException(404, "Order not found")
        if actor.role != "admin" and actor.id != order.customer_id:
            raise HTTPException(403, "Access denied")

    async def stream():
        while not await request.is_disconnected():
            snapshot = await asyncio.to_thread(tracking_snapshot, order_id)
            if not snapshot:
                break
            yield "data: " + json.dumps(snapshot) + "\n\n"
            if snapshot["status"] in ("DELIVERED", "CANCELLED"):
                break
            await asyncio.sleep(2)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})