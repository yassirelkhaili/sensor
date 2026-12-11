#!/usr/bin/env python3

"""
dashboard.py - Temperatur-Dashboard

Empfängt die Temperaturwerte per MQTT und zeigt sie im Browser
als Live-Diagramm an (http://<ip>:5000).

Projekt:  Serverraum-Kühlung, Schultech GmbH
Autor:    Yassir Elkhaili
Klasse:   FA24E
Erstellt: 11.12.2026
Version:  1.0
"""

import os
from collections import deque
from datetime import datetime

import paho.mqtt.client as mqtt
from flask import Flask, jsonify

BROKER_IP = os.environ.get("BROKER_IP", "172.22.246.128")
BROKER_PORT = int(os.environ.get("BROKER_PORT", "1883"))
TOPIC = os.environ.get("TOPIC", "test/schule")
MAX_POINTS = 120
UPPER_LIMIT = 25.0
LOWER_LIMIT = 23.0

readings = deque(maxlen=MAX_POINTS)
app = Flask(__name__)

PAGE = """<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<title>Serverraum-Temperatur</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4"></script>
<style>
  body { font-family: sans-serif; max-width: 900px; margin: 2rem auto; padding: 0 1rem; }
  #current { font-size: 3rem; font-weight: bold; }
  .muted { color: #666; }
</style>
</head>
<body>
<h1>Serverraum-Temperatur</h1>
<p><span id="current">–</span> <span class="muted" id="time"></span></p>
<canvas id="chart"></canvas>
<script>
const chart = new Chart(document.getElementById("chart"), {
  type: "line",
  data: { labels: [], datasets: [
    { label: "Temperatur (°C)", data: [], borderColor: "#2563eb", tension: 0.2, pointRadius: 2 },
    { label: "Kühlung an ab", data: [], borderColor: "#dc2626", borderDash: [6, 4], pointRadius: 0 },
    { label: "Kühlung aus unter", data: [], borderColor: "#16a34a", borderDash: [6, 4], pointRadius: 0 }
  ]},
  options: { animation: false, scales: { y: { title: { display: true, text: "°C" } } } }
});

async function update() {
  const res = await fetch("/data");
  const data = await res.json();
  chart.data.labels = data.times;
  chart.data.datasets[0].data = data.values;
  chart.data.datasets[1].data = data.times.map(() => data.upper);
  chart.data.datasets[2].data = data.times.map(() => data.lower);
  chart.update();
  if (data.values.length) {
    document.getElementById("current").textContent = data.values.at(-1).toFixed(2) + " °C";
    document.getElementById("time").textContent = "zuletzt: " + data.times.at(-1);
  }
}
update();
setInterval(update, 5000);
</script>
</body>
</html>
"""


@app.route("/")
def index():
    return PAGE


@app.route("/data")
def data():
    return jsonify(
        times=[time for time, _ in readings],
        values=[value for _, value in readings],
        upper=UPPER_LIMIT,
        lower=LOWER_LIMIT,
    )


def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code.is_failure:
        print(f"Broker hat die Verbindung abgelehnt: {reason_code}")
    else:
        client.subscribe(TOPIC)
        print(f"Verbunden, abonniert: {TOPIC}")


def on_message(client, userdata, msg):
    try:
        value = float(msg.payload.decode())
    except ValueError:
        return
    readings.append((datetime.now().strftime("%H:%M:%S"), value))


def start_mqtt():
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    username = os.environ.get("MQTT_USER")
    if username:
        client.username_pw_set(username, os.environ.get("MQTT_PASSWORD"))
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect_async(BROKER_IP, BROKER_PORT)
    client.loop_start()


if __name__ == "__main__":
    start_mqtt()
    app.run(host="0.0.0.0", port=5000)
