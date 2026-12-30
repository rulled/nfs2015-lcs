"""Native PP configuration invariants, not a GPU rendering test."""

import configparser
import hashlib
import math
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ID = "NFS 2015 LCS Edition"
FILTER = ROOT / "src" / ID / f"{ID}.ini"
SCRIPT = ROOT / "src" / ID / "purelcs_scripts" / f"{ID}.lua"
LUT = "b28c7bf6a5c551af68740c6f48042392f1e54b862713a0f6afe857f209050fc1"


def read_filter():
    config = configparser.ConfigParser(interpolation=None, strict=True)
    config.optionxform = str
    config.read_string(FILTER.read_text(encoding="ascii"))
    return config


def test_distinct_name_and_authorship():
    config = read_filter()
    assert config["ABOUT"]["NAME"] == ID
    assert "Vatsky" in config["ABOUT"]["AUTHOR"]
    assert config["ABOUT"]["CSP_EDITOR"].isdigit()


def test_original_w_resource_is_byte_exact_and_available():
    asset = ROOT / "src" / "extension" / "textures" / "color_grading" / read_filter()["EXT_COLOR_GRADING"]["FILE"]
    assert hashlib.sha256(asset.read_bytes()).hexdigest() == LUT
    with Image.open(asset) as im:
        assert im.size == (1024, 32)
        assert im.mode == "RGBA"


def test_assets_referenced_by_filter_are_relative_and_exist():
    config = read_filter()
    for sec, key in [("EXT_COLOR_GRADING", "FILE")]:
        name = config[sec][key].replace("\\", "/")
        assert not Path(name).is_absolute()
        assert "/" not in name and ".." not in name
        assert FILTER.is_file()
        assert (ROOT / "src" / "extension" / "textures" / "color_grading" / name).is_file()


def test_values_parse_finite_in_native_lexicon():
    config = read_filter()
    allowed_vector_sizes = {
        "LATERAL_DISPERSION": 2, "UNIFORM_DISPERSION": 2, "METERING_AREA_OFFSET": 2,
        "METERING_AREA_SIZE": 2, "COLOR": 4, "DIFFRACTION_RING_OUTER_COLOR": 4,
        "HEAT_PARTICLE_COLOR": 3, "HEAT_PARTICLE_POSITION_VELOCITY": 3,
    }
    for section in config.sections():
        for key, value in config[section].items():
            if key in {"NAME", "AUTHOR", "VERSION", "DESCRIPTION", "FILE"}:
                continue
            values = value.split(",") if key in allowed_vector_sizes else [value]
            assert len(values) == allowed_vector_sizes.get(key, 1), (section, key)
            assert all(math.isfinite(float(item)) for item in values), (section, key)


def test_no_duplicate_or_old_video_preset_paths():
    config = read_filter()
    assert config["OPTIMIZATIONS"]["FIXED_WIDTH"] == "0"
    assert config["FEEDBACK"]["ENABLED"] == "0"
    assert config["LENSDISTORTION"]["ENABLED"] == "0"
    assert config["AIRYDISC"]["ENABLED"] == "0"
    assert config["ANTIALIAS"]["ENABLED"] == "0"


def test_namespaced_pure_script_matches_filter_stem():
    assert SCRIPT.is_file(), f"Pure PP script missing: {SCRIPT}"
    content = SCRIPT.read_text(encoding="utf-8")
    assert "init_pure_script" in content
    assert "update_pure_script" in content
