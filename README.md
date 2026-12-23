# Tomato Live Backend
**Live API:** https://tomato-live-backend-vjbk.onrender.com/docs
FastAPI backend prototype for food-delivery order management, rider dispatch, payment verification, live order tracking and ML-based customer support.

## Technology
Python, FastAPI, SQLAlchemy, SQLite (local), PostgreSQL (deployment), JWT, HMAC-SHA256, asyncio, Server-Sent Events and scikit-learn.

## Local setup (Windows PowerShell)
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:JWT_SECRET = python -c "import secrets; print(secrets.token_urlsafe(32))"
$env:ENABLE_EVAL_ACTORS = "true"
$env:PAYMENT_WEBHOOK_SECRET = "whsec_aiopen_r2_test"
$env:DEMO_PASSWORD = "TomatoDemo2026!"
python -m uvicorn main:app --reload
```

- Swagger API: http://127.0.0.1:8000/docs
- Health: http://127.0.0.1:8000/health
- .env.example lists configuration; set environment variables explicitly.
- PostgreSQL URL is optional locally. Use a persistent database when hosted.

## Synthetic demo logins
POST /api/auth/login with username and password.
- demo_customer / TomatoDemo2026!
- demo_restaurant / TomatoDemo2026!
- demo_rider / TomatoDemo2026!

These accounts are seeded when DEMO_PASSWORD is set. Rider must send a location ping to become online. The login response includes actor ID and JWT. Use Bearer authentication for protected endpoints. Demo accounts and evaluation endpoint are for isolated synthetic data only.

## Evaluation hooks
POST /api/eval/actors (when ENABLE_EVAL_ACTORS=true):
```json
{"riders":2,"restaurants":1,"customers":1,"near":{"lat":17.385,"lng":78.4867},"rider_capacity":2}
```
Returns synthetic IDs, tokens and rider capacities.

| Method | Endpoint |
|---|---|
| POST | /api/auth/login |
| POST | /api/orders |
| GET | /api/orders/{order_id} |
| POST | /api/orders/{order_id}/status |
| POST | /api/payments/webhook |
| POST | /api/riders/{rider_id}/location |
| GET | /api/riders/{rider_id}/offers |
| POST | /api/riders/{rider_id}/offers/{offer_id}/accept |
| GET | /api/orders/{order_id}/track |
| POST | /api/support/ask |
| GET | /health |

## Flow
1. Customer creates order using Idempotency-Key.
2. Signed mock payment confirms payment; duplicate event IDs are ignored.
3. Restaurant accepts the paid order and marks it READY.
4. Background dispatch worker offers order to nearest available online rider within 10 km.
5. Offer expires in 30 seconds; worker attempts another eligible rider.
6. Assigned rider marks PICKED_UP and DELIVERED.
7. Customer receives live SSE updates (location, status and estimated arrival).

Location pings refresh rider availability; 60 seconds of inactivity marks a rider offline. Order tracking uses an approximate straight-line ETA, not live traffic or road-routing data.

Mock payment webhook: sign timestamp + "." + raw JSON body using HMAC-SHA256 and send X-Signature: t=<timestamp>,v1=<hex digest>. The evaluation secret is test-only. Never use it for actual payments.

## Automated verification
```powershell
python test_api.py
python test_dispatch.py
python simulate.py
```
Tests create isolated temporary SQLite databases.
- Smoke: authorization, order idempotency, unpaid acceptance, invalid signature, replay, concurrent retry, delivery and support.
- Dispatch: nearest candidate, expired offer, capacity and reassignment.
- Local simulator: 200 orders, 100 moving riders, all 200 assigned in 24.20 seconds in one observed batched run before final hardening, with no duplicate assignment or capacity violation.

This is a local prototype result, not evidence of production throughput or 50,000 daily orders.

## ML support
TF-IDF + Logistic Regression classifies status, delay and unrelated intents using synthetic examples. Database-backed tools return actual order status and available delay reasons. No external LLM or fabricated traffic data is used.

## Known limitations
Single worker process; in-memory queue with recovery of READY orders during startup. Location data is queried from SQL and ranked by distance; no distributed geo-index or live maps. Production-scale workload, multi-worker dispatch and full security testing remain future work.

See ARCHITECTURE.md for design details.

## AI usage disclosure
I used ChatGPT for step-by-step implementation, code suggestions, debugging and test/documentation assistance. I created and edited the project on my laptop, ran the local API and test commands, fixed errors, inspected results and committed the files to GitHub. I am responsible for understanding, reviewing and explaining the implementation.