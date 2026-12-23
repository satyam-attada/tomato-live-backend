import os
from sqlalchemy import select
from database import SessionLocal
from models import Actor
from auth import passwords

def seed_demo():
    password = os.getenv("DEMO_PASSWORD")
    if not password:
        return
    with SessionLocal() as db:
        for role in ("customer", "restaurant", "rider"):
            username = "demo_" + role
            actor = db.scalar(select(Actor).where(Actor.username == username))
            if actor is None:
                db.add(Actor(
                    role=role, username=username,
                    password_hash=passwords.hash(password),
                    latitude=17.385, longitude=78.4867,
                    capacity=2 if role == "rider" else 0
                ))
        db.commit()