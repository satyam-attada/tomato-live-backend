import os, tempfile, time, json, hmac, hashlib
from pathlib import Path
from uuid import uuid4

folder = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = "sqlite:///" + (Path(folder.name)/"test.db").as_posix()
os.environ["ENABLE_EVAL_ACTORS"] = "true"
os.environ["PAYMENT_WEBHOOK_SECRET"] = "whsec_aiopen_r2_test"

from fastapi.testclient import TestClient
from main import app
from database import engine

def auth(a):
    return {"Authorization": "Bearer "+a["token"]}

with TestClient(app) as c:
    a = c.post("/api/eval/actors", json={
        "riders":2,"restaurants":1,"customers":1,
        "near":{"lat":17.385,"lng":78.4867},
        "rider_capacity":1
    }).json()
    r1,r2 = a["riders"]
    customer = a["customers"][0]
    restaurant = a["restaurants"][0]

    def route(r):
        return "/api/riders/"+r["id"]

    def ping():
        for r,lat in [(r1,17.3851),(r2,17.39)]:
            assert c.post(route(r)+"/location",json={"lat":lat,"lng":78.4867},headers=auth(r)).status_code == 200

    def ready():
        order = c.post("/api/orders",json={"restaurant_id":restaurant["id"],"total":100},
            headers={**auth(customer),"Idempotency-Key":str(uuid4())}).json()
        oid = order["id"]
        raw = json.dumps({"id":str(uuid4()),"type":"payment.succeeded","data":{"order_id":oid,"amount":100}}).encode()
        ts = str(int(time.time()))
        sig = hmac.new(b"whsec_aiopen_r2_test",ts.encode()+b"."+raw,hashlib.sha256).hexdigest()
        assert c.post("/api/payments/webhook",content=raw,headers={"X-Signature":f"t={ts},v1={sig}","Content-Type":"application/json"}).status_code == 200
        for s in ("ACCEPTED","READY"):
            assert c.post("/api/orders/"+oid+"/status",json={"status":s},headers=auth(restaurant)).status_code == 200
        return oid

    def offers(r):
        return c.get(route(r)+"/offers",headers=auth(r)).json()["offers"]

    def wait_offer(r,oid,seconds=8):
        end = time.monotonic()+seconds
        next_ping = 0
        while time.monotonic()<end:
            if time.monotonic() >= next_ping:
                ping()
                next_ping = time.monotonic()+5
            for o in offers(r):
                if o["order_id"]==oid:
                    return o["offer_id"]
            time.sleep(0.2)
        raise AssertionError("Offer not received")

    def accept(r,offer):
        return c.post(route(r)+"/offers/"+offer+"/accept",headers=auth(r))

    ping()
    first = ready()
    old = wait_offer(r1,first)
    print("PASS nearest rider selected; waiting for expiry",flush=True)
    new = wait_offer(r2,first,seconds=40)
    assert accept(r1,old).status_code == 409
    assert accept(r2,new).status_code == 200
    print("PASS expired offer reassigned")

    second = ready()
    second_offer = wait_offer(r1,second)
    assert accept(r1,second_offer).status_code == 200

    third = ready()
    time.sleep(2)
    assert not offers(r1) and not offers(r2)
    print("PASS both riders at capacity")

    for s in ("PICKED_UP","DELIVERED"):
        assert c.post("/api/orders/"+first+"/status",json={"status":s},headers=auth(r2)).status_code == 200

    third_offer = wait_offer(r2,third)
    assert accept(r2,third_offer).status_code == 200
    print("PASS capacity released; waiting order assigned")

engine.dispose()
folder.cleanup()
print("ALL DISPATCH TESTS PASSED")