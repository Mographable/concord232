"""
Push zone states to Home Assistant over MQTT, with MQTT discovery.

Topics (prefix defaults to "concord232"):

    <prefix>/availability            "online" / "offline" (retained, LWT)
    <prefix>/zone/<n>/state          "ON" / "OFF" (retained)
    homeassistant/binary_sensor/concord232/zone_<n>/config   discovery (retained)

Zones are announced from the controller's zone table (configured zone names
in ADT mode, or the panel's equipment list in standard mode) and again for
any new zone the first time it reports.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Mapping, Optional, Set

LOG = logging.getLogger(__name__)

ACTIVE_STATES = {"Tripped", "Faulted", "Alarm"}


def zone_payload(zone_state: Any) -> str:
    states = zone_state if isinstance(zone_state, (list, tuple)) else [zone_state]
    return "ON" if ACTIVE_STATES.intersection(str(s) for s in states) else "OFF"


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "zone"


class ZoneMqttPublisher:
    def __init__(
        self,
        client: Any,
        ctrl: Any,
        topic_prefix: str,
        *,
        discovery_prefix: str = "homeassistant",
        logger: Optional[logging.Logger] = None,
    ) -> None:
        self._client = client
        self._ctrl = ctrl
        self._prefix = topic_prefix.strip().strip("/")
        self._discovery = discovery_prefix.strip().strip("/")
        self._log = logger or LOG
        self._announced: Set[int] = set()

    @property
    def availability_topic(self) -> str:
        return "%s/availability" % self._prefix

    def state_topic(self, number: int) -> str:
        return "%s/zone/%d/state" % (self._prefix, number)

    def discovery_topic(self, number: int) -> str:
        return "%s/binary_sensor/concord232/zone_%d/config" % (self._discovery, number)

    def discovery_config(self, zone: Mapping[str, Any]) -> dict:
        n = int(zone["zone_number"])
        name = zone.get("zone_text") or "Zone %d" % n
        cfg = {
            "name": name,
            "unique_id": "concord232_zone_%d" % n,
            "default_entity_id": "binary_sensor.%s" % slugify(name),
            "state_topic": self.state_topic(n),
            "payload_on": "ON",
            "payload_off": "OFF",
            "availability_topic": self.availability_topic,
            "payload_available": "online",
            "payload_not_available": "offline",
        }
        if zone.get("device_class"):
            cfg["device_class"] = zone["device_class"]
        return cfg

    # --- publishing ----------------------------------------------------------

    def _publish(self, topic: str, payload: str) -> None:
        try:
            self._client.publish(topic, payload, qos=1, retain=True)
        except Exception:
            self._log.exception("MQTT publish failed topic=%s", topic)

    def announce(self, zone: Mapping[str, Any]) -> None:
        n = int(zone["zone_number"])
        self._publish(self.discovery_topic(n), json.dumps(self.discovery_config(zone)))
        self._announced.add(n)

    def publish_state(self, zone: Mapping[str, Any]) -> None:
        self._publish(self.state_topic(int(zone["zone_number"])), zone_payload(zone["zone_state"]))

    def on_connected(self) -> None:
        """Call on every (re)connect: availability, discovery, current states."""
        self._publish(self.availability_topic, "online")
        for zone in list(self._ctrl.zones.values()):
            self.announce(zone)
            self.publish_state(zone)
        self._log.info("MQTT: announced %d zones", len(self._announced))

    def on_zone_status(self, decoded: Mapping[str, Any]) -> None:
        """Message handler for ZONE_STATUS (called after the zone table is updated)."""
        key = "p%sz%s" % (decoded["partition_number"], decoded["zone_number"])
        zone = self._ctrl.zones.get(key)
        if zone is None:
            return
        if int(zone["zone_number"]) not in self._announced:
            self.announce(zone)
        self.publish_state(zone)
