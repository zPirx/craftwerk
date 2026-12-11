"""The vision switch beside the agent header's and the Settings preset dropdowns."""
from panel_driver import run_case


def test_the_vision_switches_mirror_the_preset(tmp_path):
    r = run_case("vision_toggle", tmp_path)
    assert r["shown"] == [True, True, True, True]  # --mmproj in the template: the switch exists, on
    assert r["off"] == [False, False, 0, "vis *"]  # the header click saved vision off and dropped --mmproj
    assert r["back"] == [True, True, 1]
    assert r["none"][:2] == [False, False] and "no image encoder" in r["none"][2]


def test_a_preset_loading_an_image_encoder_has_the_vision_switch():
    from craftwerk.ui_qt.shared import model_overrides as mo
    assert mo.base_defaults({"server_command_template": "srv --mmproj {p}"}) == {"vision": "on"}
    assert mo.base_defaults({"server_command_template": "srv"}) == {}
    declared = {"server_command_template": "srv --mmproj {p}", "server_parameters": {"vision": {"default": "off"}}}
    assert mo.base_defaults(declared) == {"vision": "off"}
