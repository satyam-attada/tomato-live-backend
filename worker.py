import asyncio
import logging
from sqlalchemy import select
from database import SessionLocal
from models import Order
from dispatch import dispatch_order

loop = None
queue = None
pending = set()
waiting = set()
task = None


def _enqueue(order_id):
    if order_id not in pending:
        pending.add(order_id)
        queue.put_nowait(order_id)


def enqueue(order_id):
    if loop is not None and not loop.is_closed():
        loop.call_soon_threadsafe(_enqueue, order_id)


def wake_waiting():
    if loop is not None and not loop.is_closed():
        loop.call_soon_threadsafe(_wake_waiting)


def _wake_waiting():
    for order_id in list(waiting):
        waiting.discard(order_id)
        _enqueue(order_id)


async def run_worker():
    while True:
        order_id = await queue.get()
        pending.discard(order_id)
        waiting.discard(order_id)
        try:
            delay = await asyncio.to_thread(dispatch_order, order_id)
            if delay == 0:
                waiting.add(order_id)
            elif delay is not None:
                loop.call_later(delay, _enqueue, order_id)
        except Exception:
            logging.exception("Dispatch failed for %s", order_id)
            loop.call_later(5, _enqueue, order_id)
        finally:
            queue.task_done()


def ready_orders():
    with SessionLocal() as db:
        return db.scalars(select(Order.id).where(Order.status == "READY")).all()


async def start_worker():
    global loop, queue, task
    loop = asyncio.get_running_loop()
    queue = asyncio.Queue()
    task = asyncio.create_task(run_worker())
    for order_id in await asyncio.to_thread(ready_orders):
        _enqueue(order_id)


async def stop_worker():
    if task:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)