from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

sys.path.insert(0, str(SCRIPTS_DIR))
import calc_ct_marcus as cm


def test_parse_multiwfn_esp():
    res = cm.parse_multiwfn_output((FIXTURES_DIR / "mwfn_esp.out").read_text(encoding="utf-8"))
    assert res["task"] == "esp"
    assert res["volume_a3"] == pytest.approx(177.82135)
    assert res["surface_area_a2"] == pytest.approx(210.021)
    assert res["min_esp_kcal"] == pytest.approx(-28.45)
    assert res["max_esp_kcal"] == pytest.approx(35.12)
    assert res["mpi_kcal"] == pytest.approx(10.4049)
    assert res["nu"] == pytest.approx(0.2184)


def test_parse_multiwfn_charges_mpp_and_hole_elec():
    chg = cm.parse_multiwfn_output((FIXTURES_DIR / "mwfn_adch.out").read_text(encoding="utf-8"))
    assert chg["task"] == "charges"
    assert len(chg["atoms"]) == 4
    assert chg["total_charge"] == pytest.approx(0.0, abs=1e-9)

    mpp = cm.parse_multiwfn_output((FIXTURES_DIR / "mwfn_mpp.out").read_text(encoding="utf-8"))
    assert mpp["task"] == "mpp"
    assert mpp["mpp_a"] == pytest.approx(0.1245)
    assert mpp["sdp_a"] == pytest.approx(0.482)

    he = cm.parse_multiwfn_output((FIXTURES_DIR / "mwfn_hole_elec.out").read_text(encoding="utf-8"))
    assert he["task"] == "hole_elec"
    assert he["d_index_a"] == pytest.approx(2.45)
    assert he["sr_index"] == pytest.approx(0.6123)
    assert he["t_index_a"] == pytest.approx(-0.54)
    assert he["hdi"] == pytest.approx(8.42)
    assert he["edi"] == pytest.approx(7.95)


def test_multiwfn_cli_json():
    p = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "calc_ct_marcus.py"), "multiwfn", str(FIXTURES_DIR / "mwfn_esp.out")],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(p.stdout)
    assert data["task"] == "esp"
    assert data["mpi_kcal"] == pytest.approx(10.4049)
