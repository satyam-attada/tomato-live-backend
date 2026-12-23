import os
import time
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from database import SessionLocal
from models import Actor
from auth import create_token

router = APIRouter(prefix="/api/eval")

class Nearby(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)

class ActorsInput(BaseModel):
    riders: int = Field(ge=0, le=500)
    restaurants: int = Field(ge=0, le=500)
    customers: int = Field(ge=0, le=500)
    near: Nearby
    rider_capacity: int = Field(default=2, ge=1, le=10)

@router.post("/actors")
def create_actors(data: ActorsInput):
    if os.getenv("ENABLE_EVAL_ACTORS", "false").lower() != "true":
        raise HTTPException(403, "Evaluation disabled")
    result = {"riders": [], "restaurants": [], "customers": []}
    with SessionLocal() as db:
        for key, role in [("riders", "rider"), ("restaurants", "restaurant"), ("customers", "customer")]:
            for _ in range(getattr(data, key)):
                actor = Actor(role=role, latitude=data.near.lat, longitude=data.near.lng, capacity=data.rider_capacity if role == "rider" else 0, last_seen=time.time() if role == "rider" else None)
                db.add(actor)
                db.flush()
                info = {"id": actor.id, "token": create_token(actor)}
                if role == "rider":
                    info["capacity"] = actor.capacity
                result[key].append(info)
        db.commit()
    return result