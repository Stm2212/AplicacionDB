import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import asyncio_mqtt as aiomqtt
from pydantic import ValidationError

from backend.core.config import settings
from backend.core.logging import get_logger
from backend.domain.models import SensorDataModel
from backend.domain.schemas import SensorDataCreate
from backend.infrastructure.repositories.data_repository import DataRepository
from backend.infrastructure.repositories.sensor_repository import SensorRepository

logger = get_logger(__name__)

_PENDING_TIMEOUT = 30


class MqttClient:
    def __init__(self) -> None:
        self._data_repo = DataRepository()
        self._sensor_repo = SensorRepository()
        self._pending_data: dict[str, dict[str, Any]] = {}
        self._topics: set[str] = set(settings.MQTT_TOPICS)
        self._running = False
        self.message_callback: Callable[[SensorDataModel], Awaitable[None]] | None = None

    def _make_client(self) -> aiomqtt.Client:
        return aiomqtt.Client(
            hostname=settings.MQTT_BROKER,
            port=settings.MQTT_PORT,
            username=settings.MQTT_USERNAME or None,
            password=settings.MQTT_PASSWORD or None,
        )

    async def disconnect(self) -> None:
        self._running = False
        logger.info("MQTT client disconnecting")

    async def publish(self, topic: str, payload: str) -> None:
        async with self._make_client() as client:
            await client.publish(topic, payload, qos=1)

    def _get_sensor_id_from_topic(self, topic: str) -> str | None:
        parts = topic.split("/")
        if len(parts) < 3:
            return None
        return "/".join(parts[:-2])

    def _get_measurement_type(self, topic: str) -> str | None:
        parts = topic.split("/")
        if len(parts) < 3:
            return None
        return parts[-1]

    def _expire_stale_pending(self) -> None:
        now = time.monotonic()
        stale = [
            sid
            for sid, data in self._pending_data.items()
            if now - data.get("_ts", 0) > _PENDING_TIMEOUT
        ]
        for sid in stale:
            logger.warning("Expiring stale pending data for sensor %s", sid)
            del self._pending_data[sid]

    async def _resolve_sensor_id(self, topic_prefix: str) -> str | None:
        sensor = await self._sensor_repo.find_by_topic_prefix(topic_prefix)
        if sensor is None:
            logger.warning("No sensor found for topic prefix '%s'", topic_prefix)
            return None
        return sensor.id

    async def _handle_message(self, message: aiomqtt.Message) -> None:
        topic = message.topic.value

        try:
            payload: dict[str, Any] = json.loads(message.payload.decode())
        except json.JSONDecodeError:
            logger.warning("Invalid JSON payload from topic %s", topic)
            return

        measurement_type = self._get_measurement_type(topic)
        if measurement_type is None:
            logger.warning("Unrecognized topic format: %s", topic)
            return

        if "command" in topic.split("/"):
            logger.info("Command response on %s: %s", topic, payload)
            return

        topic_prefix = self._get_sensor_id_from_topic(topic)
        if topic_prefix is None:
            return

        sensor_id = await self._resolve_sensor_id(topic_prefix)
        if sensor_id is None:
            return

        self._expire_stale_pending()

        if sensor_id not in self._pending_data:
            self._pending_data[sensor_id] = {"_ts": time.monotonic()}

        value = payload.get("value")
        if not isinstance(value, (int, float)):
            logger.warning("Non-numeric value from %s: %s", topic, value)
            return
        if measurement_type == "temperature":
            self._pending_data[sensor_id]["temperature"] = value
        elif measurement_type == "humidity":
            self._pending_data[sensor_id]["humidity"] = value

        pending = self._pending_data[sensor_id]
        if "temperature" in pending and "humidity" in pending:
            try:
                validated = SensorDataCreate(
                    sensor_id=sensor_id,
                    temperature=pending["temperature"],
                    humidity=pending["humidity"],
                )
            except ValidationError as e:
                logger.warning("Invalid sensor data from %s: %s", topic, e.errors())
                del self._pending_data[sensor_id]
                return

            sensor_data = SensorDataModel(
                sensor_id=validated.sensor_id,
                temperature=validated.temperature,
                humidity=validated.humidity,
                timestamp=datetime.now(UTC),
            )
            await self._data_repo.create(sensor_data)
            del self._pending_data[sensor_id]

            if self.message_callback is not None:
                await self.message_callback(sensor_data)

    async def start(self) -> None:
        self._running = True
        while self._running:
            try:
                async with self._make_client() as client:
                    for topic in self._topics:
                        await client.subscribe(topic)
                    logger.info("MQTT listener started on %d topics", len(self._topics))
                    async with client.messages() as messages:
                        async for message in messages:
                            if not self._running:
                                break
                            await self._handle_message(message)
            except aiomqtt.MqttError:
                if not self._running:
                    break
                logger.exception(
                    "MQTT connection lost — reconnecting in %d seconds",
                    settings.MQTT_RECONNECT_DELAY,
                )
                await asyncio.sleep(settings.MQTT_RECONNECT_DELAY)
            except asyncio.CancelledError:
                self._running = False
                break


mqtt_client = MqttClient()


async def get_mqtt_client() -> MqttClient:
    return mqtt_client
