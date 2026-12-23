import os
import tempfile
import time
import json
import hmac
import hashlib
from pathlib import Path
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor

folder = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = "sqlite:///" + (Path(folder.name) / "test.db").as_posix()
os.environ["ENABLE_EVAL_ACTORS"] = "true"
os.environ["PAYMENT_WEBHOOK_SECRET"] = "whsec_aiopen_r2_test"

from fastapi.testclient import TestClient
from main import app
from database import engine

def headers(actor):
    return {"Authorization": "Bearer " + actor["token"]}

with TestClient(app) as c:
    actors = c.post("/api/eval/actors", json={
        "riders": 2, "restaurants": 1, "customers": 2,
        "near": {"lat": 17.385, "lng": 78.4867},
        "rider_capacity": 1
    }).json()
    customer, stranger = actors["customers"]
    restaurant = actors["restaurants"][0]
    h = {**headers(customer), "Idempotency-Key": str(uuid4())}
    body = {"restaurant_id": restaurant["id"], "total": 250}
    o = c.post("/api/orders", json=body, headers=h).json()
    url = "/api/orders/" + o["id"]
    assert c.get(url).status_code == 401
    assert c.get(url, headers=headers(stranger)).status_code == 403
    assert c.post("/api/orders", json=body, headers=h).json()["id"] == o["id"]
    assert c.post("/api/orders", json={**body, "total": 251}, headers=h).status_code == 409
    assert c.post(url+"/status", json={"status":"ACCEPTED"}, headers=headers(restaurant)).status_code == 409
    print("PASS auth, idempotency, unpaid order")

    event = json.dumps({"id": str(uuid4()), "type":"payment.succeeded",
                        "data":{"order_id":o["id"], "amount":250}}).encode()
    ts = str(int(time.time()))
    sig = hmac.new(b"whsec_aiopen_r2_test", ts.encode()+b"."+event, hashlib.sha256).hexdigest()
    ph = {"Content-Type":"application/json", "X-Signature":f"t={ts},v1={sig}"}
    p = "/api/payments/webhook"
    assert c.post(p, content=event, headers={**ph,"X-Signature":f"t={ts},v1=bad"}).status_code == 401
    assert c.post(p, content=event, headers=ph).json()["status"] == "payment_recorded"
    assert c.post(p, content=event, headers=ph).json()["status"] == "duplicate_ignored"
    print("PASS signed payment and replay protection")

    for status in ("ACCEPTED", "READY"):
        assert c.post(url+"/status", json={"status":status}, headers=headers(restaurant)).status_code == 200

    offer = None
    for _ in range(50):
        for rider in actors["riders"]:
            base = "/api/riders/" + rider["id"]
            offers = c.get(base+"/offers", headers=headers(rider)).json()["offers"]
            if offers:
                offer = offers[0]
                break
        if offer:
            break
        time.sleep(0.1)
    assert offer is not None

    def accept(_):
        return c.post(base+"/offers/"+offer["offer_id"]+"/accept", headers=headers(rider))

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(accept, range(4)))
    assert all(r.status_code == 200 for r in results)
    assert c.get(url, headers=headers(customer)).json()["rider_id"] == rider["id"]
    print("PASS concurrent acceptance")

    for status in ("PICKED_UP", "DELIVERED"):
        assert c.post(url+"/status", json={"status":status}, headers=headers(rider)).status_code == 200
    answer = c.post("/api/support/ask", json={"order_id":o["id"],"question":"Where is my order?"}, headers=headers(customer)).json()
    assert answer["order_status"] == "DELIVERED"
    assert answer["eta_seconds"] == 0
    print("PASS delivery and ML support")

engine.dispose()
folder.cleanup()
print("ALL SMOKE TESTS PASSED")