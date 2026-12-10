#!/usr/bin/env python3

"""
test_sensor.py - Unit-Tests für den Temperatursensor

Ausführen: python3 -m pytest -v

Projekt:  Serverraum-Kühlung, Schultech GmbH
Autor:    Yassir Elkhaili
Klasse:   FA24E
Erstellt: 04.12.2026
Version:  1.0
"""

import pytest

from sensor import (
    Config,
    connect_broker,
    find_sensor_file,
    format_temperature,
    parse_temperature,
    poll_loop,
    read_temperature,
    run,
    run_cycle,
)

# ---------------------------------------------------------------------------
# Helpers: fake data and a fake MQTT client
# ---------------------------------------------------------------------------

VALID = (
    "6e 01 4b 46 7f ff 02 10 71 : crc=71 YES\n"
    "6e 01 4b 46 7f ff 02 10 71 t=22875\n"
)
NEGATIVE = (
    "ec ff 4b 46 7f ff 0c 10 1c : crc=1c YES\n"
    "ec ff 4b 46 7f ff 0c 10 1c t=-1250\n"
)
BAD_CRC = (
    "6e 01 4b 46 7f ff 02 10 71 : crc=71 NO\n"
    "6e 01 4b 46 7f ff 02 10 71 t=22875\n"
)
NO_T_VALUE = (
    "6e 01 4b 46 7f ff 02 10 71 : crc=71 YES\n"
    "6e 01 4b 46 7f ff 02 10 71\n"
)
POWER_ON_VALUE = (
    "50 05 4b 46 7f ff 0c 10 1c : crc=1c YES\n"
    "50 05 4b 46 7f ff 0c 10 1c t=85000\n"
)


class FakeClient:
    """Records everything the code does with the MQTT client."""

    def __init__(self, fail_connect=False, log=None):
        self.fail_connect = fail_connect
        self.log = log if log is not None else []
        self.published = []
        self.connected_to = None
        self.loop_started = False
        self.loop_stopped = False
        self.disconnected = False

    def connect(self, host, port, *args, **kwargs):
        if self.fail_connect:
            raise ConnectionRefusedError("connection refused")
        self.connected_to = (host, port)

    def publish(self, topic, payload, *args, **kwargs):
        self.log.append("publish")
        self.published.append((topic, payload))

    def loop_start(self):
        self.loop_started = True

    def loop_stop(self):
        self.loop_stopped = True

    def disconnect(self):
        self.disconnected = True


def make_device_dir(tmp_path, names):
    """Creates a fake /sys/bus/w1/devices folder."""
    for name in names:
        folder = tmp_path / name
        folder.mkdir()
        (folder / "w1_slave").write_text(VALID)
    return tmp_path


TOPIC = "serverraum/temperatur"

# ---------------------------------------------------------------------------
# Finding the sensor
# ---------------------------------------------------------------------------


def test_find_sensor_returns_w1_slave_path(tmp_path):
    """find_sensor_file() should find the folder starting with '28-' and return the path to its w1_slave file (other folders like w1_bus_master1 are ignored)."""
    base = make_device_dir(tmp_path, ["28-0123456789ab", "w1_bus_master1"])
    path = find_sensor_file(str(base))
    assert path == str(base / "28-0123456789ab" / "w1_slave")


def test_find_sensor_without_sensor_raises_clear_error(tmp_path):
    """If there is no '28-' folder, find_sensor_file() should raise a RuntimeError whose message mentions 'DS18B20'."""
    base = make_device_dir(tmp_path, ["w1_bus_master1"])
    with pytest.raises(RuntimeError, match="DS18B20"):
        find_sensor_file(str(base))


# ---------------------------------------------------------------------------
# Reading and parsing
# ---------------------------------------------------------------------------


def test_parse_valid_value():
    """parse_temperature() should turn 't=22875' into 22.875 (degrees Celsius) when the first line ends with YES."""
    assert parse_temperature(VALID) == pytest.approx(22.875)


def test_parse_negative_value():
    """parse_temperature() should handle negative values: 't=-1250' becomes -1.25."""
    assert parse_temperature(NEGATIVE) == pytest.approx(-1.25)


def test_parse_bad_checksum_returns_none():
    """If the first line ends with NO (checksum wrong), parse_temperature() should return None."""
    assert parse_temperature(BAD_CRC) is None


def test_parse_missing_t_value_returns_none():
    """If the second line has no 't=', parse_temperature() should return None."""
    assert parse_temperature(NO_T_VALUE) is None


def test_parse_power_on_value_85000_returns_none():
    """'t=85000' is the sensor's power-on value (a faulty reading), so parse_temperature() should return None."""
    assert parse_temperature(POWER_ON_VALUE) is None


@pytest.mark.parametrize("text", ["", "garbage", "YES\nt=abc\n", "\n\n"])
def test_parse_broken_input_returns_none(text):
    """Empty or garbage text must not crash parse_temperature(); it should return None."""
    assert parse_temperature(text) is None


def test_read_temperature_from_file(tmp_path):
    """read_temperature() should open the file at the given path, read it and return the parsed temperature."""
    f = tmp_path / "w1_slave"
    f.write_text(VALID)
    assert read_temperature(str(f)) == pytest.approx(22.875)


def test_read_temperature_missing_file_returns_none(tmp_path):
    """If the file does not exist, read_temperature() should return None instead of crashing."""
    assert read_temperature(str(tmp_path / "does_not_exist")) is None


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------


def test_format_two_decimals():
    """format_temperature() should return the temperature as a string with 2 decimals: 22.875 -> '22.88'."""
    assert format_temperature(22.875) == "22.88"


def test_format_pads_decimals():
    """format_temperature() should always show 2 decimals, even for 21.5 -> '21.50'."""
    assert format_temperature(21.5) == "21.50"


# ---------------------------------------------------------------------------
# Sending (one cycle)
# ---------------------------------------------------------------------------


def test_cycle_publishes_valid_value_on_topic():
    """run_cycle() should read once and publish the formatted value on the given topic."""
    client = FakeClient()
    run_cycle(lambda: 22.875, client, TOPIC)
    assert client.published == [(TOPIC, "22.88")]


def test_cycle_does_not_publish_invalid_reading():
    """If the reading is None, run_cycle() should not publish anything."""
    client = FakeClient()
    run_cycle(lambda: None, client, TOPIC)
    assert client.published == []


def test_cycle_returns_true_when_sent_false_when_not():
    """run_cycle() should return True if it published, False if it did not."""
    assert run_cycle(lambda: 20.0, FakeClient(), TOPIC) is True
    assert run_cycle(lambda: None, FakeClient(), TOPIC) is False


# ---------------------------------------------------------------------------
# Polling
# ---------------------------------------------------------------------------


def test_each_cycle_reads_then_publishes_then_sleeps():
    """poll_loop() should do, in this order, per cycle: read, publish, sleep."""
    log = []
    client = FakeClient(log=log)

    def read():
        log.append("read")
        return 22.0

    def sleep(seconds):
        log.append("sleep")

    poll_loop(read, client, TOPIC, interval=5, sleep_fn=sleep, max_cycles=2)
    assert log == ["read", "publish", "sleep", "read", "publish", "sleep"]


def test_loop_waits_configured_interval():
    """poll_loop() should call sleep_fn with the given interval after every cycle."""
    waits = []
    poll_loop(lambda: 22.0, FakeClient(), TOPIC,
              interval=5, sleep_fn=waits.append, max_cycles=3)
    assert waits == [5, 5, 5]


def test_failed_reading_does_not_stop_loop():
    """Invalid readings (None) are skipped, but poll_loop() keeps going and publishes the valid ones."""
    values = iter([None, 23.0, None, 24.0])
    client = FakeClient()
    poll_loop(lambda: next(values), client, TOPIC,
              interval=5, sleep_fn=lambda s: None, max_cycles=4)
    assert client.published == [(TOPIC, "23.00"), (TOPIC, "24.00")]


def test_read_error_exception_does_not_stop_loop():
    """If reading raises an OSError (e.g. sensor unplugged), the loop must not crash; the next cycle runs normally."""
    calls = {"n": 0}

    def read():
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("sensor unplugged")
        return 22.0

    client = FakeClient()
    poll_loop(read, client, TOPIC, interval=5,
              sleep_fn=lambda s: None, max_cycles=2)
    assert client.published == [(TOPIC, "22.00")]


# ---------------------------------------------------------------------------
# Connection
# ---------------------------------------------------------------------------


def test_connect_uses_configured_host_and_port():
    """connect_broker() should call client.connect() with the given host and port."""
    client = FakeClient()
    connect_broker(client, "192.168.1.10", 1883)
    assert client.connected_to == ("192.168.1.10", 1883)


def test_unreachable_broker_raises_clear_error():
    """If connecting fails, connect_broker() should raise a ConnectionError whose message contains the broker IP."""
    client = FakeClient(fail_connect=True)
    with pytest.raises(ConnectionError, match="192.168.1.10"):
        connect_broker(client, "192.168.1.10", 1883)


def test_ctrl_c_disconnects_cleanly():
    """run() should connect and start the MQTT loop; on Ctrl+C (KeyboardInterrupt) it should stop the loop and disconnect cleanly."""
    client = FakeClient()

    def sleep(seconds):
        raise KeyboardInterrupt

    run(client, lambda: 22.0, Config(broker_ip="192.168.1.10"), sleep_fn=sleep)
    assert client.loop_started
    assert client.loop_stopped
    assert client.disconnected


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


def test_config_defaults():
    """Config should have defaults: port 1883, topic 'serverraum/temperatur', interval 5 seconds."""
    cfg = Config(broker_ip="192.168.1.10")
    assert cfg.broker_port == 1883
    assert cfg.topic == "serverraum/temperatur"
    assert cfg.interval == 5


def test_run_uses_values_from_config():
    """run() should use the IP, port, topic and interval from the Config, not hardcoded values."""
    client = FakeClient()
    waits = []
    cfg = Config(broker_ip="10.0.0.7", broker_port=1999,
                 topic="test/topic", interval=2)
    run(client, lambda: 21.0, cfg, sleep_fn=waits.append, max_cycles=1)
    assert client.connected_to == ("10.0.0.7", 1999)
    assert client.published == [("test/topic", "21.00")]
    assert waits == [2]