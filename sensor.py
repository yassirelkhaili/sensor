#!/usr/bin/env python3

"""
sensor.py - Temperatursensor

Liest die Temperatur von einem DS18B20-Sensor aus und sendet sie
alle 5 Sekunden per MQTT an den Broker.

Projekt:  Serverraum-Kühlung, Schultech GmbH
Autor:    Yassir Elkhaili
Klasse:   FA24E
Erstellt: 04.12.2026
Version:  1.0
"""

import logging
import os
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path as systemPath

VALID_CHECKSUM_MARKER = "YES"
TEMPERATURE_PREFIX = "t="
SENSOR_DEFAULT_READING = 85000
MILLIDEGREES_PER_DEGREE = 1000

logger = logging.getLogger(__name__)


@dataclass
class Config:
    broker_ip: str = "172.22.246.128"
    broker_port: int = 1883
    topic: str = "serverraum/temperatur"
    interval: float = 5


def find_sensor_file(devices_folder: str = "/sys/bus/w1/devices") -> str:
    try:
        sensor_folders: list = list(systemPath(devices_folder).glob("28-*"))
        sensor_file = str(sensor_folders[0] / "w1_slave")
    except IndexError:
        logger.error("Kein DS18B20 gefunden. Verkabelung prüfen!")

        raise RuntimeError("Kein DS18B20 gefunden. Verkabelung prüfen!") from None

    logger.info("Sensor gefunden: %s", sensor_file)

    return sensor_file


def connect_broker(client, *args, **kwargs) -> None:
    cfg = Config(*args, **kwargs)

    try:
        client.connect(cfg.broker_ip, cfg.broker_port)
    except OSError as exception:
        message = f"Broker {cfg.broker_ip}:{cfg.broker_port} nicht erreichbar"

        logger.error(message)

        raise ConnectionError(message) from exception


def format_temperature(temperatur: float, exponent: str = "0.01") -> str:
    return str(Decimal(temperatur).quantize(Decimal(exponent)))


def parse_temperature(reading: str) -> float | None:
    lines = reading.strip().splitlines()

    if len(lines) < 2:
        return None

    checksum_line, data_line = lines[0], lines[1]
    if not checksum_line.strip().endswith(VALID_CHECKSUM_MARKER):
        return None

    if TEMPERATURE_PREFIX not in data_line:
        return None

    raw_value = data_line.split(TEMPERATURE_PREFIX)[1]

    try:
        millidegrees = int(raw_value)
    except ValueError:
        return None

    if millidegrees == SENSOR_DEFAULT_READING:
        return None

    return millidegrees / MILLIDEGREES_PER_DEGREE


def read_temperature_file(temp_file_path: str) -> str | None:
    try:
        with open(temp_file_path) as f:
            return f.read()
    except OSError as os_exception:
        logger.warning("%s nicht lesbar (%s)", temp_file_path, os_exception.strerror)
    return None


def read_temperature(temp_file_path: str) -> float | None:
    temp_file_text = read_temperature_file(temp_file_path)

    if temp_file_text is None:
        return None

    return parse_temperature(temp_file_text)


def run_cycle(read_fn: Callable[[], float | None], client, topic: str) -> bool:
    try:
        temp = read_fn()
    except OSError as exception:
        logger.warning("Sensor nicht lesbar: %s", exception)
        return False

    if temp is None:
        logger.warning("Ungültige Messung, wird übersprungen")
        return False

    payload = format_temperature(temp)

    client.publish(topic, payload)

    logger.debug("Gesendet: %s °C", payload)

    return True


def poll_loop(
    read_fn: Callable[[], float | None],
    client,
    topic: str,
    interval: float,
    sleep_fn: Callable[[float], None] = time.sleep,
    max_cycles: int | None = None,
) -> None:
    cycles_done = 0

    while max_cycles is None or cycles_done < max_cycles:
        run_cycle(read_fn, client, topic)

        sleep_fn(interval)

        cycles_done += 1


def run(
    client,
    read_fn: Callable[[], float | None],
    config: Config,
    sleep_fn: Callable[[float], None] = time.sleep,
    max_cycles: int | None = None,
) -> None:
    logger.info("Programm startet (Intervall: %s s)", config.interval)

    connect_broker(client, config.broker_ip, config.broker_port)

    client.loop_start()

    logger.info("Mit Broker %s:%s verbunden", config.broker_ip, config.broker_port)

    try:
        poll_loop(read_fn, client, config.topic, config.interval, sleep_fn, max_cycles)
    except KeyboardInterrupt:
        logger.info("Programm beendet")
    finally:
        client.loop_stop()
        client.disconnect()


def create_mqtt_client():
    from paho.mqtt.client import CallbackAPIVersion
    from paho.mqtt.client import Client as mqttClient

    client = mqttClient(CallbackAPIVersion.VERSION2)

    username = os.environ.get("MQTT_USER")

    if username:
        client.username_pw_set(username, os.environ.get("MQTT_PASSWORD"))
    return client


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
    )


def main() -> None:
    setup_logging()

    try:
        temp_file_path = find_sensor_file()
        run(create_mqtt_client(), lambda: read_temperature(temp_file_path), Config())
    except (RuntimeError, ConnectionError):
        sys.exit(1)


if __name__ == "__main__":
    main()
