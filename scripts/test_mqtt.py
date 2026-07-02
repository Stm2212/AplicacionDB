"""Publish test sensor data via MQTT and verify it's stored in MongoDB.

Usage:
  python test_mqtt.py                         # publish + verify via Docker exec
  python test_mqtt.py --count 5               # publish 5 readings
  python test_mqtt.py --temp 30 --hum 70      # custom values
  python test_mqtt.py --seed-only             # publish only, no verification
"""

import argparse
import json
import os
import subprocess
import time

import paho.mqtt.client as mqtt
import requests

os.environ.setdefault("PYTHONIOENCODING", "utf-8")

TOPIC_PREFIX = "esp32-01"
MQTT_BROKER = "localhost"
MQTT_PORT = 1883
API_BASE = "http://localhost:3001"
MONGO_CONTAINER = "iot-mongodb"


def _get_sensor_id() -> str | None:
    """Query MongoDB for the sensor ID matching TOPIC_PREFIX."""
    try:
        result = subprocess.run(
            [
                "docker",
                "exec",
                MONGO_CONTAINER,
                "mongosh",
                "IoT",
                "--quiet",
                "--eval",
                f"db.sensors.findOne({{mqtt_topic_prefix:'{TOPIC_PREFIX}'}},{{_id:1}})",
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        for line in result.stdout.splitlines():
            line = line.strip()
            if "ObjectId(" in line:
                return line.split("'")[1] if "'" in line else None
        return None
    except Exception as e:
        print(f"Warning: could not resolve sensor ID: {e}")
        return None


def publish_data(temperature: float, humidity: float) -> None:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    if os.environ.get("MQTT_USERNAME") and os.environ.get("MQTT_PASSWORD"):
        client.username_pw_set(os.environ["MQTT_USERNAME"], os.environ["MQTT_PASSWORD"])
    client.connect(MQTT_BROKER, MQTT_PORT, 10)
    client.loop_start()

    temp_topic = f"{TOPIC_PREFIX}/report/temperature"
    hum_topic = f"{TOPIC_PREFIX}/report/humidity"

    client.publish(temp_topic, json.dumps({"value": temperature}), qos=1)
    print(f"  Published temperature: {temperature}C  ->  {temp_topic}")

    client.publish(hum_topic, json.dumps({"value": humidity}), qos=1)
    print(f"  Published humidity:    {humidity}%  ->  {hum_topic}")

    time.sleep(0.5)
    client.loop_stop()
    client.disconnect()


def verify_mongodb(sensor_id: str, expected_temp: float, expected_hum: float) -> bool:
    result = subprocess.run(
        [
            "docker",
            "exec",
            MONGO_CONTAINER,
            "mongosh",
            "IoT",
            "--quiet",
            "--eval",
            f"db.sensor_data.find({{sensor_id:'{sensor_id}'}}).sort({{timestamp:-1}}).limit(5).forEach(d=>print(d.temperature,d.humidity,d._id))",
        ],
        capture_output=True,
        text=True,
        timeout=15,
    )
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if not lines:
        print("  x No sensor_data found in MongoDB")
        return False

    for line in lines:
        parts = line.split()
        if len(parts) >= 3:
            temp_str, hum_str, _ = parts[0], parts[1], parts[2]
            try:
                temp = float(temp_str)
                hum = float(hum_str)
            except ValueError:
                continue
            if abs(temp - expected_temp) < 0.1 and abs(hum - expected_hum) < 0.1:
                print(f"  OK Match found: temp={temp}, hum={hum}")
                return True
            print(f"  - Found: temp={temp}, hum={hum}")

    print(f"  x No exact match for temp={expected_temp}, hum={expected_hum}")
    return False


def verify_api(token: str | None = None) -> None:
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    resp = requests.get(f"{API_BASE}/api/v1/data?page=1&page_size=5", headers=headers)
    if resp.ok:
        data = resp.json()
        print(f"  OK API returned {len(data.get('items', []))} records")
    elif resp.status_code == 401:
        print("  - API: 401 (needs auth token) -- use --token to check via API")
    else:
        print(f"  - API: {resp.status_code} {resp.text[:100]}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Test MQTT -> MongoDB pipeline")
    parser.add_argument(
        "--temp", type=float, default=25.5, help="Temperature value (default: 25.5)"
    )
    parser.add_argument("--hum", type=float, default=60.0, help="Humidity value (default: 60.0)")
    parser.add_argument(
        "--count", type=int, default=3, help="Number of readings to send (default: 3)"
    )
    parser.add_argument("--no-verify", action="store_true", help="Skip MongoDB verification")
    parser.add_argument("--seed-only", action="store_true", help="Only seed, no verification")
    parser.add_argument("--token", help="JWT token for API verification")
    args = parser.parse_args()

    print(f"Publishing {args.count} sensor readings...")
    for i in range(args.count):
        temp = round(args.temp + i * 1.5, 1)
        hum = round(args.hum + i * 2.0, 1)
        print(f"\n[{i + 1}/{args.count}]")
        publish_data(temp, hum)
        time.sleep(0.3)

    if args.seed_only:
        print("\nDone. Data published - check Mongo or API manually.")
        return

    # Wait for backend to process messages
    print("\nWaiting 3s for backend to process messages...")
    time.sleep(3)

    sensor_id = _get_sensor_id()
    if not sensor_id:
        print(
            f"\nCould not resolve sensor ID for prefix '{TOPIC_PREFIX}'. "
            "Run scripts/seed_data.py first."
        )
        return

    print(f"\nVerifying in MongoDB (sensor_id={sensor_id})...")
    for i in range(args.count):
        temp = round(args.temp + i * 1.5, 1)
        hum = round(args.hum + i * 2.0, 1)
        verify_mongodb(sensor_id, temp, hum)

    print("\nVerifying via API...")
    verify_api(args.token)


if __name__ == "__main__":
    main()
