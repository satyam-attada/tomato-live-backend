from fastapi import FastAPI

app = FastAPI(title="Tomato Live API")

@app.get("/health")
def health():
    return {"status": "ok"}