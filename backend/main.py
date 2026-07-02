"""Main entry point for IoT Dashboard API."""

import asyncio
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from backend.api.v1.admin import router as admin_router
from backend.api.v1.auth import router as auth_router
from backend.api.v1.dashboard import router as dashboard_router
from backend.api.v1.data import router as data_router
from backend.api.v1.sensors import router as sensors_router
from backend.api.websocket.manager import ws_manager
from backend.core.config import settings
from backend.core.exceptions import register_exception_handlers
from backend.core.logging import setup_logging
from backend.infrastructure.database.migrator import close_mongo, init_db
from backend.infrastructure.database.mongo import db_manager
from backend.infrastructure.database.sql import sql_db_manager
from backend.infrastructure.mqtt.client import mqtt_client

_mqtt_task: asyncio.Task | None = None
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=[f"{settings.RATE_LIMIT_PER_MINUTE}/minute"],
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _mqtt_task
    setup_logging()
    await db_manager.connect()
    await sql_db_manager.connect()
    await init_db()
    await sql_db_manager.init_tables()

    async def mqtt_broadcast(sensor_data):
        await ws_manager.broadcast(
            {
                "type": "sensor_data",
                "payload": {
                    "id": sensor_data.id,
                    "sensor_id": sensor_data.sensor_id,
                    "temperature": sensor_data.temperature,
                    "humidity": sensor_data.humidity,
                    "timestamp": sensor_data.timestamp.isoformat(),
                },
            }
        )

    mqtt_client.message_callback = mqtt_broadcast
    _mqtt_task = asyncio.create_task(mqtt_client.start())
    await ws_manager.start_heartbeat()
    yield
    if _mqtt_task:
        _mqtt_task.cancel()
        try:
            await _mqtt_task
        except asyncio.CancelledError:
            pass
    await ws_manager.stop_heartbeat()
    await mqtt_client.disconnect()
    await close_mongo()
    await sql_db_manager.close()


app = FastAPI(
    title=settings.APP_NAME,
    description="API Backend para el Dashboard IoT - IFTS N°14",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_exception_handlers(app)

app.include_router(auth_router, prefix=settings.API_V1_PREFIX)
app.include_router(sensors_router, prefix=settings.API_V1_PREFIX)
app.include_router(data_router, prefix=settings.API_V1_PREFIX)
app.include_router(dashboard_router, prefix=settings.API_V1_PREFIX)
app.include_router(admin_router, prefix=settings.API_V1_PREFIX)

if settings.METRICS_ENABLED:
    Instrumentator().instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)


@app.get("/health")
@limiter.exempt
async def health_check(request: Request):
    mongo_ok = await db_manager.ping()
    pg_ok = await sql_db_manager.ping()
    all_ok = mongo_ok and pg_ok
    return {
        "status": "healthy" if all_ok else "degraded",
        "mongodb": "connected" if mongo_ok else "disconnected",
        "postgresql": "connected" if pg_ok else "disconnected",
        "version": "1.0.0",
    }


if __name__ == "__main__":
    uvicorn.run(
        "backend.main:app",
        host="0.0.0.0",
        port=3001,
        reload=settings.DEBUG,
        log_level=settings.LOG_LEVEL.lower(),
    )
