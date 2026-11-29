from concord232.server.api import show_zone, zone_state_str


def test_zone_state_is_plain_string_for_home_assistant() -> None:
    assert zone_state_str(["Normal"]) == "Normal"
    assert zone_state_str(["Tripped"]) == "Tripped"
    assert zone_state_str([]) == "Normal"
    assert zone_state_str("Normal") == "Normal"
    z = {
        "partition_number": 1,
        "area_number": 0,
        "group_number": "",
        "zone_number": 1,
        "zone_text": "Front Door",
        "zone_state": ["Normal"],
        "zone_type": "Unknown",
    }
    assert show_zone(z)["state"] == "Normal"
