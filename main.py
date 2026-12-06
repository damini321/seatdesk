"""SeatDesk API application. Run with: uvicorn main:app --port 8000"""
import logging
import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("seatdesk")

app = FastAPI(title="SeatDesk API")

# CORS: allow exactly one browser origin (the Part D client).
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5500"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def time_requests(request: Request, call_next):
    """Measure each request, add X-Process-Time to the response and log one line."""
    start = time.perf_counter()
    response = await call_next(request)
    elapsed = time.perf_counter() - start
    response.headers["X-Process-Time"] = f"{elapsed:.4f}"
    logger.info("%s %s -> %s in %.4fs", request.method, request.url.path, response.status_code, elapsed)
    return response


@app.get("/health")
def health():
    return {"status": "ok"}