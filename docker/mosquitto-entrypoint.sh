#!/bin/sh
set -e

PASSWD_FILE=/tmp/mosquitto.passwd

if [ ! -f "$PASSWD_FILE" ]; then
  if [ -n "$MQTT_PASS_FILE" ] && [ -f "$MQTT_PASS_FILE" ]; then
    MQTT_PASS="$(cat "$MQTT_PASS_FILE")"
  fi
  touch "$PASSWD_FILE"
  mosquitto_passwd -b "$PASSWD_FILE" "${MQTT_USER:-iot_device}" "${MQTT_PASS:-iot_pass}"
  chown mosquitto:mosquitto "$PASSWD_FILE"
  chmod 0700 "$PASSWD_FILE"
  echo "Created mosquitto password file for user: $MQTT_USER"
fi

if [ $# -eq 0 ]; then
  set -- /usr/sbin/mosquitto -c /mosquitto/config/mosquitto.conf
fi

exec "$@"
