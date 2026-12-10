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
import sys
import time
from dataclasses import dataclass
from decimal import *
from pathlib import Path as systemPath

from paho.mqtt.client import Client as mqttClient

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


def find_sensor_file(devices_folder: str = "/sys/bus/w1/devices"):
    try:
        sensor_folders: list = list(systemPath(devices_folder).glob("28-*"))
        return str(sensor_folders[0] / "w1_slave")
    except IndexError:
        raise RuntimeError("Kein DS18B20 gefunden. Verkabelung prüfen!")


def connect_broker(*args, **kwargs):
    cfg = Config(*args, **kwargs)
    mqttClient.connect(cfg.broker_ip, cfg.broker_port)


def format_temperature(temperatur: str, exponent: str = "0.01"):
    return Decimal(temperatur).quantize(exponent)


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


def read_temperature_file(temp_file_path: str) -> str | RuntimeError:
    try:
        with open(temp_file_path) as f:
            temp_file_text = f.read()
        return temp_file_text
    except OSError as os_exception:
        print(
            f"Warnung: {temp_file_path} nicht lesbar ({os_exception.strerror}), neuer Versuch in 5 s"
        )
    return None


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
    )
    logger.info("Programm startet (Intervall: %s s)", Config.interval)

    while True:
        try:
            temp_file_path: str = find_sensor_file()
            temp_file_text: str = read_temperature_file(temp_file_path)
            temp: str = parse_temperature(temp_file_text)
            format_temperature(temperatur=temp)
        except RuntimeError as exception:
            print(f"Fehler: {exception}")
            sys.exit(1)
        time.sleep(Config.interval)


if __name__ == "__main__":
    main()
