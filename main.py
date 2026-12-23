from contextlib import asynccontextmanager
from fastapi import FastAPI
from database import Base, engine
from orders import router as orders_router
from auth import router as auth_router
from eval_actors import router as eval_router
from payments import router as payments_router
from riders import router as riders_router
from tracking import router as tracking_router
from support import router as support_router
from worker import start_worker, stop_worker

@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    await start_worker()
    yield
    await stop_worker()

app = FastAPI(title="Tomato Live API", lifespan=lifespan)
app.include_router(orders_router)
app.include_router(auth_router)
app.include_router(eval_router)
app.include_router(payments_router)
app.include_router(riders_router)
app.include_router(tracking_router)
app.include_router(support_router)

@app.get("/health")
async def health():
    return {"status": "ok"}