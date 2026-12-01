"""Tests for MQTT zone publishing with Home Assistant discovery."""

import json
import logging

from concord232.adt import parse_zone_names
from concord232.concord import AlarmPanelInterface
from concord232.mqtt_zones import ZoneMqttPublisher, slugify, zone_payload


class FakeClient:
    def __init__(self) -> None:
        self.msgs = []

    def publish(self, topic, payload, qos=0, retain=False):
        self.msgs.append((topic, payload, retain))

    def last(self, topic):
        return [p for t, p, _ in self.msgs if t == topic][-1]


NL = chr(10)


def make():
    panel = AlarmPanelInterface("fake", 0.01, logging.getLogger("test"))
    panel.adt_mode = True
    panel.seed_adt_panel(
        parse_zone_names("1=Front Door:door; 12=Entry Motion:motion; 15=Upstairs Smoke:smoke")
    )
    client = FakeClient()
    pub = ZoneMqttPublisher(client, panel, "concord232")
    panel.register_message_handler("ZONE_STATUS", pub.on_zone_status)
    return panel, client, pub


def test_payload_and_slug() -> None:
    assert zone_payload(["Normal"]) == "OFF"
    assert zone_payload(["Tripped"]) == "ON"
    assert zone_payload(["Bypassed"]) == "OFF"
    assert slugify("Upstairs Stairs Hall Smoke") == "upstairs_stairs_hall_smoke"


def test_on_connected_announces_all_zones_retained() -> None:
    panel, client, pub = make()
    pub.on_connected()
    assert client.last("concord232/availability") == "online"
    cfg = json.loads(client.last("homeassistant/binary_sensor/concord232/zone_1/config"))
    assert cfg["name"] == "Front Door"
    assert cfg["unique_id"] == "concord232_zone_1"
    assert cfg["default_entity_id"] == "binary_sensor.front_door"
    assert cfg["device_class"] == "door"
    assert cfg["state_topic"] == "concord232/zone/1/state"
    assert client.last("concord232/zone/12/state") == "OFF"
    assert all(retain for _, _, retain in client.msgs)


def test_zone_change_is_pushed_immediately() -> None:
    panel, client, pub = make()
    pub.on_connected()
    # real ADT frame payload for zone 1 open, converted to concord format
    panel.handle_message([0x07, 0x21, 0x01, 0x00, 0x00, 0x01, 0x01, 0x2B])
    assert client.last("concord232/zone/1/state") == "ON"
    panel.handle_message([0x07, 0x21, 0x01, 0x00, 0x00, 0x01, 0x00, 0x2A])
    assert client.last("concord232/zone/1/state") == "OFF"


def test_unlisted_zone_is_announced_on_first_report() -> None:
    panel, client, pub = make()
    pub.on_connected()
    panel.handle_message([0x07, 0x21, 0x01, 0x00, 0x00, 0x09, 0x01, 0x33])
    cfg = json.loads(client.last("homeassistant/binary_sensor/concord232/zone_9/config"))
    assert cfg["name"] == "Zone 9" and "device_class" not in cfg
    assert client.last("concord232/zone/9/state") == "ON"


def test_keypad_display_discovery_and_state() -> None:
    panel, client, pub = make()
    panel.keypad_display = "SAT NOV 28" + NL + "04:39 PM P1"
    pub.on_connected()
    cfg = json.loads(client.last("homeassistant/sensor/concord232/keypad_display/config"))
    assert cfg["unique_id"] == "concord232_keypad_display"
    assert cfg["state_topic"] == "concord232/keypad/display"
    assert client.last("concord232/keypad/display") == "SAT NOV 28 | 04:39 PM P1"
    assert json.loads(client.last("concord232/keypad/attributes")) == {
        "line1": "SAT NOV 28",
        "line2": "04:39 PM P1",
    }
    pub.on_display("ENTER CODE")
    assert client.last("concord232/keypad/display") == "ENTER CODE"
