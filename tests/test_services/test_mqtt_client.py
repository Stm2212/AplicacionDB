import json
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.infrastructure.mqtt.client import MqttClient


@pytest.fixture
def mqtt_client():
    return MqttClient()


class TestTopicParsing:
    def test_get_sensor_id_from_topic_valid(self, mqtt_client: MqttClient):
        result = mqtt_client._get_sensor_id_from_topic("esp32-01/report/temperature")
        assert result == "esp32-01"

    def test_get_sensor_id_from_topic_too_short(self, mqtt_client: MqttClient):
        result = mqtt_client._get_sensor_id_from_topic("too/short")
        assert result is None

    def test_get_measurement_type_temperature(self, mqtt_client: MqttClient):
        result = mqtt_client._get_measurement_type("esp32-01/report/temperature")
        assert result == "temperature"

    def test_get_measurement_type_humidity(self, mqtt_client: MqttClient):
        result = mqtt_client._get_measurement_type("esp32-01/report/humidity")
        assert result == "humidity"

    def test_get_measurement_type_too_short(self, mqtt_client: MqttClient):
        result = mqtt_client._get_measurement_type("short")
        assert result is None


class TestPendingExpiry:
    def test_expire_stale_removes_old(self, mqtt_client: MqttClient):
        mqtt_client._pending_data["sensor-1"] = {
            "_ts": time.monotonic() - 60,
            "temperature": 25.0,
        }
        mqtt_client._expire_stale_pending()
        assert "sensor-1" not in mqtt_client._pending_data

    def test_expire_stale_keeps_fresh(self, mqtt_client: MqttClient):
        mqtt_client._pending_data["sensor-1"] = {
            "_ts": time.monotonic(),
            "temperature": 25.0,
        }
        mqtt_client._expire_stale_pending()
        assert "sensor-1" in mqtt_client._pending_data

    def test_expire_stale_empty(self, mqtt_client: MqttClient):
        mqtt_client._expire_stale_pending()
        assert len(mqtt_client._pending_data) == 0


class TestHandleMessage:
    @patch("backend.infrastructure.mqtt.client.SensorRepository")
    async def test_valid_temp_and_humidity(self, mock_sensor_repo, mqtt_client: MqttClient):
        mock_repo_instance = AsyncMock()
        mock_repo_instance.find_by_topic_prefix = AsyncMock(return_value=MagicMock(id="sensor-1"))
        mock_sensor_repo.return_value = mock_repo_instance
        mqtt_client._sensor_repo = mock_repo_instance

        mqtt_client._data_repo = AsyncMock()
        mqtt_client._data_repo.create = AsyncMock()
        mqtt_client.message_callback = AsyncMock()

        mock_temp_msg = MagicMock()
        mock_temp_msg.topic.value = "esp32-01/report/temperature"
        mock_temp_msg.payload = json.dumps({"value": 25.5}).encode()

        mock_hum_msg = MagicMock()
        mock_hum_msg.topic.value = "esp32-01/report/humidity"
        mock_hum_msg.payload = json.dumps({"value": 60.0}).encode()

        await mqtt_client._handle_message(mock_temp_msg)
        assert "sensor-1" in mqtt_client._pending_data
        assert mqtt_client._pending_data["sensor-1"].get("temperature") == 25.5

        await mqtt_client._handle_message(mock_hum_msg)
        assert mqtt_client._data_repo.create.called
        mqtt_client.message_callback.assert_called_once()

    @patch("backend.infrastructure.mqtt.client.SensorRepository")
    async def test_invalid_json(self, mock_sensor_repo, mqtt_client: MqttClient):
        mock_msg = MagicMock()
        mock_msg.topic.value = "esp32-01/report/temperature"
        mock_msg.payload = b"not-json"

        await mqtt_client._handle_message(mock_msg)
        assert len(mqtt_client._pending_data) == 0

    @patch("backend.infrastructure.mqtt.client.SensorRepository")
    async def test_non_numeric_value(self, mock_sensor_repo, mqtt_client: MqttClient):
        mock_repo_instance = AsyncMock()
        mock_repo_instance.find_by_topic_prefix = AsyncMock(return_value=MagicMock(id="sensor-1"))
        mock_sensor_repo.return_value = mock_repo_instance
        mqtt_client._sensor_repo = mock_repo_instance

        mock_msg = MagicMock()
        mock_msg.topic.value = "esp32-01/report/temperature"
        mock_msg.payload = json.dumps({"value": "not-a-number"}).encode()

        await mqtt_client._handle_message(mock_msg)
        assert (
            "sensor-1" not in mqtt_client._pending_data
            or "temperature" not in mqtt_client._pending_data.get("sensor-1", {})
        )

    @patch("backend.infrastructure.mqtt.client.SensorRepository")
    async def test_unknown_sensor(self, mock_sensor_repo, mqtt_client: MqttClient):
        mock_repo_instance = AsyncMock()
        mock_repo_instance.find_by_topic_prefix = AsyncMock(return_value=None)
        mock_sensor_repo.return_value = mock_repo_instance
        mqtt_client._sensor_repo = mock_repo_instance

        mock_msg = MagicMock()
        mock_msg.topic.value = "unknown/report/temperature"
        mock_msg.payload = json.dumps({"value": 25.0}).encode()

        await mqtt_client._handle_message(mock_msg)
        assert len(mqtt_client._pending_data) == 0

    @patch("backend.infrastructure.mqtt.client.SensorRepository")
    async def test_command_topic_ignored(self, mock_sensor_repo, mqtt_client: MqttClient):
        mock_repo_instance = AsyncMock()
        mock_repo_instance.find_by_topic_prefix = AsyncMock(return_value=None)
        mock_sensor_repo.return_value = mock_repo_instance
        mqtt_client._sensor_repo = mock_repo_instance

        mock_msg = MagicMock()
        mock_msg.topic.value = "esp32-01/command/reboot"
        mock_msg.payload = json.dumps({"value": "ok"}).encode()

        await mqtt_client._handle_message(mock_msg)
        assert len(mqtt_client._pending_data) == 0

    @patch("backend.infrastructure.mqtt.client.SensorRepository")
    async def test_value_out_of_range_validation(self, mock_sensor_repo, mqtt_client: MqttClient):
        mock_repo_instance = AsyncMock()
        mock_repo_instance.find_by_topic_prefix = AsyncMock(return_value=MagicMock(id="sensor-1"))
        mock_sensor_repo.return_value = mock_repo_instance
        mqtt_client._sensor_repo = mock_repo_instance

        mqtt_client._data_repo = AsyncMock()
        mqtt_client._data_repo.create = AsyncMock()

        mock_temp_msg = MagicMock()
        mock_temp_msg.topic.value = "esp32-01/report/temperature"
        mock_temp_msg.payload = json.dumps({"value": 200.0}).encode()

        mock_hum_msg = MagicMock()
        mock_hum_msg.topic.value = "esp32-01/report/humidity"
        mock_hum_msg.payload = json.dumps({"value": 60.0}).encode()

        await mqtt_client._handle_message(mock_temp_msg)
        await mqtt_client._handle_message(mock_hum_msg)
        assert not mqtt_client._data_repo.create.called


class TestMakeClient:
    def test_make_client_config(self, mqtt_client: MqttClient):
        with patch("backend.infrastructure.mqtt.client.aiomqtt.Client") as mock_client_cls:
            mock_client_cls.return_value = MagicMock()

            with patch("backend.infrastructure.mqtt.client.settings") as mock_settings:
                mock_settings.MQTT_BROKER = "mosquitto"
                mock_settings.MQTT_PORT = 1883
                mock_settings.MQTT_USERNAME = "iot_device"
                mock_settings.MQTT_PASSWORD = "iot_pass"

                mqtt_client._make_client()

                mock_client_cls.assert_called_once_with(
                    hostname="mosquitto",
                    port=1883,
                    username="iot_device",
                    password="iot_pass",
                )

    def test_make_client_no_auth(self, mqtt_client: MqttClient):
        with patch("backend.infrastructure.mqtt.client.aiomqtt.Client") as mock_client_cls:
            mock_client_cls.return_value = MagicMock()

            with patch("backend.infrastructure.mqtt.client.settings") as mock_settings:
                mock_settings.MQTT_BROKER = "mosquitto"
                mock_settings.MQTT_PORT = 1883
                mock_settings.MQTT_USERNAME = ""
                mock_settings.MQTT_PASSWORD = ""

                mqtt_client._make_client()

                mock_client_cls.assert_called_once_with(
                    hostname="mosquitto",
                    port=1883,
                    username=None,
                    password=None,
                )


class TestPublish:
    async def test_publish_calls_client(self, mqtt_client: MqttClient):
        with patch.object(mqtt_client, "_make_client") as mock_factory:
            mock_client = AsyncMock()
            mock_factory.return_value.__aenter__.return_value = mock_client

            await mqtt_client.publish("test/topic", "hello")

            mock_client.publish.assert_called_once_with("test/topic", "hello", qos=1)
