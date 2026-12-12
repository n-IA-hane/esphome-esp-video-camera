"""Check the real ESPHome dependency graph without building a firmware."""

from pathlib import Path
import subprocess
import sys

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("device", ["jpeg", "csi", "uvc"])
def test_p4_camera_has_one_video_provider(tmp_path, device):
    build = tmp_path / "build"
    config = {
        "esphome": {"name": "camera-test", "build_path": str(build)},
        "esp32": {
            "board": "esp32-p4-evboard",
            "framework": {"type": "esp-idf"},
        },
        "psram": {"mode": "hex", "speed": "200MHz"},
        "i2c": {"id": "camera_bus", "sda": "GPIO7", "scl": "GPIO8"},
        "external_components": [{
            "source": {"type": "local", "path": str(ROOT / "components")},
            "components": ["esp_video_camera"],
        }],
        "esp_video_camera": {
            "id": "camera_test",
            "name": "Camera",
            "i2c_id": "camera_bus",
            "device": device,
            "enable_uvc": device == "uvc",
            "jpeg_quality": 100,
        },
    }
    path = tmp_path / "camera.yaml"
    path.write_text(yaml.safe_dump(config))
    result = subprocess.run(
        [sys.executable, "-m", "esphome", "compile", "--only-generate", str(path)],
        capture_output=True, text=True, timeout=90,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    deps = yaml.safe_load((build / "src/idf_component.yml").read_text())["dependencies"]
    assert deps["espressif/esp_video"] == {
        "git": "https://github.com/espressif/esp-video-components.git",
        "version": "f9414be3aad71589cdbe4fb963e4a6ffeb080f75",
        "path": "esp_video",
    }
    assert not set(deps).intersection({
        "espressif/esp_h264", "espressif/esp_cam_sensor", "espressif/esp_ipa",
        "espressif/esp_sccb_intf", "espressif/usb_host_uvc",
    })
    sdk = (build / "sdkconfig.camera-test").read_text()
    assert "CONFIG_ESP32P4_SELECTS_REV_LESS_V3=y" in sdk
    assert "CONFIG_ESP_VIDEO_USE_CUSTOMIZED_ESP_H264_VERSION=y" in sdk
    assert ("CONFIG_ESP_VIDEO_ENABLE_HW_JPEG_ENC_VIDEO_DEVICE=y" in sdk) == (device == "jpeg")
    assert ("CONFIG_ESP_VIDEO_ENABLE_USB_UVC_VIDEO_DEVICE=y" in sdk) == (device == "uvc")
    cmake = (build / "src/CMakeLists.txt").read_text()
    uses_external_usb = "idf_component_optional_requires(PRIVATE \"espressif__usb\")" in cmake
    assert uses_external_usb == (device == "uvc" and "ESPHOME_IDF_VERSION=6." in sdk)
    assert "CONFIG_CAMERA_SC202CS_CUSTOMIZED_IPA_JSON_CONFIGURATION_FILE=y" in sdk
    assert (build / "esp_video_camera/sc202cs_ipa.json").read_bytes() == (
        ROOT / "components/esp_video_camera/cfg/sc202cs.json"
    ).read_bytes()


@pytest.mark.parametrize("device", ["jpeg", "csi", "/dev/video0", "/dev/video10", "uvc"])
def test_native_display_checks_apply_only_to_csi(tmp_path, device):
    config = {
        "esphome": {"name": "camera-display"},
        "esp32": {
            "board": "esp32-p4-evboard",
            "framework": {"type": "esp-idf", "advanced": {"execute_from_psram": False}},
        },
        "psram": {"mode": "hex", "speed": "200MHz"},
        "i2c": {"id": "camera_bus", "sda": "GPIO7", "scl": "GPIO8"},
        "external_components": [{
            "source": {"type": "local", "path": str(ROOT / "components")},
            "components": ["esp_video_camera"],
        }],
        "esp_ldo": [{"channel": 3, "voltage": "2.5V"}],
        "display": [{"platform": "mipi_dsi", "model": "WAVESHARE-10.1-DSI-TOUCH-A"}],
        "esp_video_camera": {
            "name": "Camera", "i2c_id": "camera_bus", "device": device, "enable_uvc": device == "uvc",
        },
    }
    path = tmp_path / "panel.yaml"
    path.write_text(yaml.safe_dump(config))
    result = subprocess.run([sys.executable, "-m", "esphome", "config", str(path)],
                            capture_output=True, text=True, timeout=45)
    if device == "uvc":
        assert result.returncode == 0, result.stdout + result.stderr
    else:
        assert result.returncode != 0
        assert "execute_from_psram: true" in result.stdout + result.stderr
