import os, tempfile, time, json, hmac, hashlib
from collections import Counter
from pathlib import Path
from uuid import uuid4

folder = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = "sqlite:///" + (Path(folder.name)/"load.db").as_posix()
os.environ["ENABLE_EVAL_ACTORS"] = "true"
os.environ["PAYMENT_WEBHOOK_SECRET"] = "whsec_aiopen_r2_test"

from fastapi.testclient import TestClient
from main import app
from database import engine

def auth(a):
    return {"Authorization":"Bearer "+a["token"]}

with TestClient(app) as c:
    start = time.monotonic()
    data = c.post("/api/eval/actors",json={
        "riders":100,"restaurants":1,"customers":1,
        "near":{"lat":17.385,"lng":78.4867},
        "rider_capacity":2
    }).json()
    riders = data["riders"]
    restaurant = data["restaurants"][0]
    customer = data["customers"][0]
    assigned = {}
    counts = Counter()

    def move(batch):
        for i,r in enumerate(riders):
            loc = {"lat":17.385+i*0.00001+batch*0.00001,"lng":78.4867}
            assert c.post("/api/riders/"+r["id"]+"/location",json=loc,headers=auth(r)).status_code == 200

    def order_ready():
        o = c.post("/api/orders",json={"restaurant_id":restaurant["id"],"total":100},
            headers={**auth(customer),"Idempotency-Key":str(uuid4())}).json()
        oid = o["id"]
        raw = json.dumps({"id":str(uuid4()),"type":"payment.succeeded","data":{"order_id":oid,"amount":100}}).encode()
        ts = str(int(time.time()))
        sig = hmac.new(b"whsec_aiopen_r2_test",ts.encode()+b"."+raw,hashlib.sha256).hexdigest()
        assert c.post("/api/payments/webhook",content=raw,headers={"X-Signature":f"t={ts},v1={sig}","Content-Type":"application/json"}).status_code == 200
        for s in ("ACCEPTED","READY"):
            assert c.post("/api/orders/"+oid+"/status",json={"status":s},headers=auth(restaurant)).status_code == 200
        return oid

    for batch in range(10):
        move(batch)
        pending = {order_ready() for _ in range(20)}
        deadline = time.monotonic()+25
        next_move = time.monotonic()+5
        while pending and time.monotonic()<deadline:
            if time.monotonic()>=next_move:
                move(batch)
                next_move = time.monotonic()+5
            for rider in riders:
                if counts[rider["id"]]>=2:
                    continue
                base = "/api/riders/"+rider["id"]
                offers = c.get(base+"/offers",headers=auth(rider)).json()["offers"]
                for offer in offers:
                    oid = offer["order_id"]
                    if oid not in pending:
                        continue
                    r = c.post(base+"/offers/"+offer["offer_id"]+"/accept",headers=auth(rider))
                    if r.status_code==200:
                        assert oid not in assigned
                        assigned[oid] = rider["id"]
                        counts[rider["id"]] += 1
                        assert counts[rider["id"]] <= 2
                        pending.remove(oid)
            time.sleep(0.1)
        assert not pending, f"Unassigned orders: {len(pending)}"
        print(f"Assigned {len(assigned)}/200",flush=True)

    for oid,rid in assigned.items():
        assert c.get("/api/orders/"+oid,headers=auth(customer)).json()["rider_id"]==rid
    assert len(assigned)==200
    assert max(counts.values())<=2
    print("PASS: 200 orders, 100 riders, no duplicate assignments or excess capacity")
    print(f"Elapsed: {time.monotonic()-start:.2f} seconds")

engine.dispose()
folder.cleanup()