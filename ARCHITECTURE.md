# Tomato Live – Architecture

## Components

```mermaid
flowchart TD
    C[Customer / Restaurant / Rider] --> API[FastAPI + JWT]
    P[Mock payment provider] --> W[Signed webhook]
    W --> DB[(SQL database)]
    API --> DB
    API -- READY event --> Q[Async queue]
    Q --> D[Dispatch worker]
    D --> DB
    D -- Expiry / retry --> Q
    C --> T[SSE tracking]
    T --> DB
    C --> S[ML support classifier]
    S --> TOOLS[Grounded order tools]
    TOOLS --> DB
```

## Data model
- Actor: role, username, password hash, location, capacity, last seen.
- Order: customer ID, restaurant ID, status, total, paid flag, idempotency key.
- PaymentEvent: unique event ID and order ID.
- RiderOffer: order ID, rider ID, expiry timestamp and state.
- Assignment: order ID primary key and unique offer ID.

## Order lifecycle
PLACED → ACCEPTED → READY → PICKED_UP → DELIVERED.
Cancellation is allowed before pickup. A restaurant cannot accept an unpaid order. Only the assigned rider can mark pickup or delivery.

## Dispatch
The HTTP handler commits READY and enqueues the order. A separate asyncio worker processes the queue and uses a database transaction to find available riders. It considers active assignments, pending offers, last location ping and Haversine distance. Offers expire after 30 seconds, then eligible alternative riders are tried. Location updates and completed/cancelled orders wake waiting orders.

## Concurrency and integrity
- One order per customer/idempotency key; different payload with the same key returns conflict.
- Order row and rider row locks on PostgreSQL protect acceptance and capacity.
- SQLite uses BEGIN IMMEDIATE to serialize writes.
- Assignment primary key guarantees one rider assignment per order.
- Same accepted offer is idempotent; an expired offer cannot be accepted.
- Payment event IDs are unique, signed and timestamp-checked. Payment and the paid state commit atomically.

## Tracking
Authenticated customer SSE endpoint emits snapshots approximately every two seconds. The snapshot includes status, rider location, ETA and online flag. ETA is calculated using straight-line distance and an assumed travel speed. A delivered/cancelled order ends streaming.

## Support
A small TF-IDF/Logistic Regression model routes questions to get_order_status or get_delay_reason. Tools read stored facts; uncertain or unrelated intents receive a limited response.

## Security and configuration
JWT with expiry; role and ownership checks; Argon2 password hashing; signed mock payment events; input validation. Keep JWT_SECRET and production database credentials outside Git. Enable evaluation hooks and demo accounts only in a synthetic evaluation deployment.

## Trade-offs and scaling
Currently the backend is one modular deployable service with one worker, a SQL database and an in-memory queue. READY orders are recovered on startup. A production design would use durable queues, indexed geo queries (Redis GEO/PostGIS), horizontal workers, transactional outbox, rate limits, monitoring and DB migrations. The current implementation does not claim those production features.

## AI assistance log
- API structure and SQLAlchemy models: ChatGPT suggestions; I created and ran files locally.
- Auth/payment/dispatch/tracking/support: ChatGPT-assisted implementation and error debugging.
- Tests: I ran smoke tests, expired-offer and rider-capacity checks, and the 200-order simulator on my laptop.
- Deployment and documentation: AI guidance; I verify the actual running service and explain the system myself.