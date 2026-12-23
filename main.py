from fastapi import FastAPI
from database import Base, engine
from orders import router as orders_router
from auth import router as auth_router
from eval_actors import router as eval_router
from payments import router as payments_router

Base.metadata.create_all(engine)
app = FastAPI(title="Tomato Live API")
app.include_router(orders_router)
app.include_router(auth_router)
app.include_router(eval_router)
app.include_router(payments_router)

@app.get("/health")
def health():
    return {"status": "ok"}