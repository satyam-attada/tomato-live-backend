from fastapi import FastAPI
from database import Base, engine
from orders import router

Base.metadata.create_all(engine)
app = FastAPI(title="Tomato Live API")
app.include_router(router)

@app.get("/health")
def health():
    return {"status": "ok"}