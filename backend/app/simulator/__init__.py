import asyncio
import logging
from ..core.db import SessionLocal
from ..services import orders

log = logging.getLogger("simulator")


async def run_simulator(interval: float = 3.0):
    """Lightweight in-process order-status advancer (no Redis/Celery). advance() is also called lazily on track."""
    while True:
        try:
            def tick():
                with SessionLocal() as db:
                    n = orders.advance_all(db)
                    return n + orders.simulate_restaurant_acceptance(db)
            await asyncio.to_thread(tick)
        except Exception:
            log.exception("simulator tick failed")
        await asyncio.sleep(interval)
