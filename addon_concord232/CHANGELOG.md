## 0.19.1

- Fix: the image build reused a cached copy of the previous code, so 0.19.0 did not actually include the keypad display. The build now busts the cache automatically on every version.

## 0.19.0

- ADT mode: the keypad display text is published over MQTT and discovered in Home Assistant as `sensor.concord_keypad_display` (lines joined with ` | `; `line1`/`line2` attributes). Topics: `<prefix>/keypad/display` and `<prefix>/keypad/attributes`. It updates whenever the keypad screen changes and is empty after a restart until the next change.

## 0.18.0

- MQTT zone push with Home Assistant discovery: when `mqtt_host` is set, every zone is announced under `homeassistant/binary_sensor/concord232/zone_<n>/config` and its state is published to `<prefix>/zone/<n>/state` (`ON`/`OFF`, retained) the moment the panel reports a change, instead of HA polling `/zones` every 10 seconds. Entities get unique IDs (editable in the UI) and keep `binary_sensor.<zone_name>` entity IDs.
- `zone_names` accepts an optional device class per zone: `1=Front Door:door; 12=Entry Motion:motion; 15=Upstairs Smoke:smoke`.
- MQTT availability topic `<prefix>/availability` with a last-will `offline`, so HA marks zones unavailable when the app stops.
- MQTT now connects in the background and keeps retrying, so it recovers if the broker starts after the app or restarts later.

## 0.17.1

- Fix: `GET /zones` returns each zone's `state` as a plain string (e.g. `"Normal"`, `"Tripped"`) instead of a list. Home Assistant's concord232 binary sensor treats any value other than the string `"Normal"` as on, so every zone showed as open.

## 0.17.0

- ADT automation module support (read-only): set `serial` to `adt:/dev/ttyUSB0` for the ADT Pulse variant of the Concord automation module (56-738-03-INS), which sends binary frames at 115200 8N1 instead of the standard ASCII protocol. Zone status, arming level and entry/exit delay are decoded; nothing is ever written to the port, and arm/disarm/keys commands are refused with a log message.
- New `zone_names` option (e.g. `1=Front Door; 2=Kitchen Slider`) to pre-create zones, since the ADT module does not answer equipment-list requests.
- Keypad-press frames from the ADT module are discarded unlogged (they contain the access code).
- Add-on now installs from the Mographable fork.

## 0.16.8

- MQTT: log clear warnings when the broker is configured without credentials or with only username or only password; call `username_pw_set` when either field is set (helps Mosquitto/HA auth failures).
- Docs: `ha-integration-gaps.md` — broker username/password for HA Mosquitto; `GET /partitions` list index vs `number` for custom integrations.

## 0.16.7

- Fix: `PanelMqttPublisher` no longer stores the touchpad-enable flag as `self.publish_touchpad`, which shadowed the `publish_touchpad` method and registered a boolean as the TOUCHPAD MQTT handler (`TypeError: 'bool' object is not callable`).

## 0.16.6

- Optional MQTT publishing for ALARM and TOUCHPAD panel events (versioned JSON payloads, `PanelMqttPublisher`, `concord232/mqtt_events.py`).
- Add-on: MQTT options for broker host/port, credentials, topic prefix, touchpad toggle, and TLS (`config.yaml` / `run.sh`).
- Fix: invoke `AlarmPanelInterface` message handlers with decoded commands (restores correct ALARM / touchpad handling).
- Docs: MQTT panel events design, implementation plan, and HA integration gaps updates (`docs-site/docs`).

## 0.16.5

- Docs: ser2net 8O1 wiring guide (`docs-site/docs/ser2net-8o1-wiring.md`); RFC2217 testing doc links and ser2net example line with parity.

## 0.16.4

- Docs: Advantech EKI-1511L-A — when to use `socket://` vs `rfc2217://`, Telnet IAC troubleshooting, Superbus testing guide (`docs-site`).
- Add `scripts/test_superbus.py` to send Concord frames and inspect ACK / panel messages (repo root on `sys.path`, no install required).
- Improve `scripts/test_rfc2217.py` (TCP preflight, default `socket://`, Concord line settings).
- Serial: optional debug logging for TX/RX and message-loop diagnostics.

## 0.16.3

- Fix broken %-format strings in command type assertion messages
- Fix CI: update test assertion for partition keyword argument
- Bump GitHub Actions to Node.js 24-compatible versions
- Format scripts with black

## 0.16.2

- Fix: serial reconnect crash loop — add post-connect settling delay, drain stale TX queue, and exponential backoff on consecutive reconnects.
- Update configuration files for improved server settings.

## 0.16.1

- Fix: add proper icon.png (256x256) and logo.png so the add-on displays an icon on the HA Apps screen.

## 0.16.0

- Add partition support to arm/disarm commands and fix partition data bug.

## 0.15.10

- Fix: add `[tool.setuptools.packages.find]` to pyproject.toml so all sub-packages (`concord232.server`, `concord232.client`) are installed.

## 0.15.9

- Fix: add `__init__.py` to `concord232/server/` and `concord232/client/` so sub-packages are installed correctly (`No module named 'concord232.server'` resolved).
- Fix: `setup.py` now uses `find_packages()` to include all sub-packages.

## 0.15.8

- Fix: run.sh now invokes `python3 -c "from concord232.main import main; main()"` directly, bypassing the broken pip-generated entry point script entirely.

## 0.15.7

- Fix: Flask API now stays up even if the serial connection fails (non-daemon thread, serial errors caught and logged).

## 0.15.6

- Fix: start Flask API before opening serial port so port 5007 is always reachable even if the serial connection is slow or fails.

## 0.15.5

- Fix: correct `concord232_server` entry point so the server starts correctly inside the add-on container.

## 0.15.4

- Improved documentation (configuration table, Advantech EKI-1511L-A default port). Default serial example set to `rfc2217://`.

## 0.15.3

- Expose port 5007 on the host so the Concord Alarm integration can reach the API.

## 0.15.2 and earlier

- See repository CHANGELOG for full history.
