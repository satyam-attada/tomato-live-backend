from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from database import Base, engine
from orders import router as orders_router
from auth import router as auth_router
from eval_actors import router as eval_router
from payments import router as payments_router
from riders import router as riders_router
from tracking import router as tracking_router
from support import router as support_router
from worker import start_worker, stop_worker
from seed_demo import seed_demo

@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    seed_demo()
    await start_worker()
    try:
        yield
    finally:
        await stop_worker()

app = FastAPI(title="Tomato Live API", lifespan=lifespan)

@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, headers=exc.headers,
        content={"error":{"code":exc.status_code,"message":str(exc.detail)}})

@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"error":{
        "code":422,"message":"Validation failed",
        "details":[{"field":".".join(map(str,e["loc"])),"message":e["msg"]} for e in exc.errors()]
    }})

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
@app.get("/", include_in_schema=False)
async def home():
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/docs")