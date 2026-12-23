from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sklearn.pipeline import make_pipeline
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from database import SessionLocal
from models import Actor, Order, Assignment
from auth import current_actor
from tracking import tracking_snapshot

router = APIRouter(prefix="/api/support")

examples = {
    "status": ["where is my order", "track my order", "what is my order status", "where is my food", "when will my food arrive", "show delivery eta", "where is my rider"],
    "delay": ["why is my order late", "why is food delayed", "what is causing the delay", "why is delivery taking so long", "why is my rider late", "reason for delay", "why hasn't my order arrived"],
    "other": ["change my password", "what is the weather", "tell me a joke", "cancel my account", "show me a menu", "how are you", "what is your name"],
}
texts, labels = [], []
for label, questions in examples.items():
    texts.extend(questions)
    labels.extend([label] * len(questions))
model = make_pipeline(TfidfVectorizer(ngram_range=(1, 2)), LogisticRegression(C=10, max_iter=200))
model.fit(texts, labels)

class SupportInput(BaseModel):
    order_id: str
    question: str = Field(min_length=1, max_length=500)


def get_order_status(order_id):
    return tracking_snapshot(order_id)


def get_delay_reason(order_id):
    with SessionLocal() as db:
        order = db.get(Order, order_id)
        assignment = db.get(Assignment, order_id)
        status = order.status
        if status in ("DELIVERED", "CANCELLED"):
            reason = status.lower()
        elif not order.is_paid:
            reason = "payment_pending"
        elif status == "PLACED":
            reason = "restaurant_acceptance_pending"
        elif status == "ACCEPTED":
            reason = "food_preparation"
        elif status == "READY" and not assignment:
            reason = "waiting_for_rider"
        elif not tracking_snapshot(order_id)["rider_online"]:
            reason = "rider_location_unavailable"
        elif status == "READY":
            reason = "waiting_for_pickup"
        else:
            reason = "in_transit_exact_delay_unknown"
        return {"status": status, "delay_reason": reason}

@router.post("/ask")
def ask(data: SupportInput, actor: Actor = Depends(current_actor)):
    with SessionLocal() as db:
        order = db.get(Order, data.order_id)
        if not order:
            raise HTTPException(404, "Order not found")
        if actor.role != "admin" and actor.id != order.customer_id:
            raise HTTPException(403, "Access denied")
    intent = model.predict([data.question])[0]
    confidence = float(max(model.predict_proba([data.question])[0]))
    if intent == "other" or confidence < 0.45:
        return {"answer": "I can help with your order status or delivery delay.", "tool_calls": []}
    if intent == "delay":
        result = get_delay_reason(data.order_id)
        reason = result["delay_reason"].replace("_", " ")
        return {"answer": f"Order status: {result['status']}. Based on available data: {reason}.", "delay_reason": result["delay_reason"], "tool_calls": ["get_delay_reason"]}
    result = get_order_status(data.order_id)
    eta = result["eta_seconds"]
    answer = f"Your order is {result['status']}."
    if eta is not None:
        answer += f" Estimated arrival: {eta} seconds."
    return {"answer": answer, "tool_calls": ["get_order_status"], "order_status": result["status"], "eta_seconds": eta}