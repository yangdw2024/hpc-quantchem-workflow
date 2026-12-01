from __future__ import annotations

import math
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

sys.path.insert(0, str(SCRIPTS_DIR))
import calc_ct_marcus as cm
import parse_fch_props as pf


def test_marcus_analytical_solutions():
    # Case 1: Activationless point (dG = -lambda_tot => barrier = 0)
    v_mev = 10.0
    lam_in = 0.20
    lam_out = 0.30
    lam_tot = 0.50
    dg = -0.50
    temp = 298.15

    res = cm.compute_marcus(v_mev=v_mev, lam_in_ev=lam_in, dg_ev=dg, lam_out_ev=lam_out, temp_k=temp)
    kbt = cm.KB_EV_K * temp
    expected_prefactor = (2.0 * math.pi / cm.HBAR_EV_S) * ((v_mev / 1000.0) ** 2) / math.sqrt(
        4.0 * math.pi * lam_tot * kbt
    )
    assert res["barrier_ev"] == pytest.approx(0.0, abs=1e-15)
    assert res["rate_s_inv"] == pytest.approx(expected_prefactor, rel=1e-12)
    assert res["tau_s"] == pytest.approx(1.0 / expected_prefactor, rel=1e-12)
    assert res["is_inverted_region"] is False

    # Case 2: Normal region vs Inverted region symmetry around dG = -lambda
    res_norm = cm.compute_marcus(v_mev=15.0, lam_in_ev=0.50, dg_ev=-0.20, lam_out_ev=0.0, temp_k=300.0)
    res_inv = cm.compute_marcus(v_mev=15.0, lam_in_ev=0.50, dg_ev=-0.80, lam_out_ev=0.0, temp_k=300.0)
    expected_barrier = ((-0.20 + 0.50) ** 2) / (4.0 * 0.50)
    assert res_norm["barrier_ev"] == pytest.approx(expected_barrier, rel=1e-12)
    assert res_inv["barrier_ev"] == pytest.approx(expected_barrier, rel=1e-12)
    assert res_norm["rate_s_inv"] == pytest.approx(res_inv["rate_s_inv"], rel=1e-12)
    assert res_norm["is_inverted_region"] is False
    assert res_inv["is_inverted_region"] is True

    with pytest.raises(ValueError):
        cm.compute_marcus(v_mev=10.0, lam_in_ev=0.0, dg_ev=-0.1, lam_out_ev=0.0)


def test_four_point_reorg_analytical():
    e1, _ = cm.extract_last_scf_from_text((FIXTURES_DIR / "reorg_1_e0_q0.log").read_text(encoding="utf-8"))
    e2, _ = cm.extract_last_scf_from_text((FIXTURES_DIR / "reorg_2_eion_q0.log").read_text(encoding="utf-8"))
    e3, _ = cm.extract_last_scf_from_text((FIXTURES_DIR / "reorg_3_eion_qion.log").read_text(encoding="utf-8"))
    e4, _ = cm.extract_last_scf_from_text((FIXTURES_DIR / "reorg_4_e0_qion.log").read_text(encoding="utf-8"))

    res = cm.compute_reorg(e1, e2, e3, e4)
    assert res["lambda1_ha"] == pytest.approx(0.005, abs=1e-10)
    assert res["lambda2_ha"] == pytest.approx(0.004, abs=1e-10)
    assert res["lambda_in_ha"] == pytest.approx(0.009, abs=1e-10)
    assert res["lambda_in_ev"] == pytest.approx(0.009 * cm.HARTREE_TO_EV, rel=1e-9)
    assert res["lambda_in_mev"] == pytest.approx(0.009 * cm.HARTREE_TO_EV * 1000.0, rel=1e-9)


def test_parse_tddft_log():
    states = cm.parse_tddft_log((FIXTURES_DIR / "g16_tddft.log").read_text(encoding="utf-8"))
    assert len(states) == 2
    s1 = states[0]
    assert s1["state"] == 1
    assert s1["energy_ev"] == pytest.approx(2.5)
    assert s1["wavelength_nm"] == pytest.approx(495.94)
    assert s1["oscillator_strength"] == pytest.approx(0.75)
    assert s1["mu_au"] == pytest.approx(2.0)
    assert s1["mu_debye"] == pytest.approx(2.0 * cm.AU_TO_DEBYE)
    assert s1["main_transitions"][0]["orbital_pair"] == "45->46"
    assert s1["main_transitions"][0]["weight_pct"] == pytest.approx(2.0 * (0.68**2) * 100.0)


def test_parse_optfreq_logs():
    ok = cm.parse_optfreq_log((FIXTURES_DIR / "g16_optfreq_ok.log").read_text(encoding="utf-8"))
    assert ok["normal_termination"] is True
    assert ok["optimization_converged"] is True
    assert ok["n_imaginary"] == 0
    assert ok["is_minimum"] is True
    assert ok["scf_hartree"] == pytest.approx(-382.14567890)
    assert ok["gibbs_free_hartree"] == pytest.approx(-382.063579)

    imag = cm.parse_optfreq_log((FIXTURES_DIR / "g16_optfreq_imag.log").read_text(encoding="utf-8"))
    assert imag["normal_termination"] is True
    assert imag["n_imaginary"] == 1
    assert imag["lowest_freq_cm1"] == pytest.approx(-42.31)
    assert imag["is_minimum"] is False

    err = cm.parse_optfreq_log((FIXTURES_DIR / "g16_optfreq_l9999.log").read_text(encoding="utf-8"))
    assert err["normal_termination"] is False
    assert err["error_termination"] is True
    assert err["error_link"] == "l9999"
    assert "MaxCycle" in err["error_diagnosis"]


def test_parse_dimer_coupling_log():
    res = cm.parse_coupling_log((FIXTURES_DIR / "g16_dimer_coupling.log").read_text(encoding="utf-8"))
    assert res["ready_for_dipro"] is True
    assert res["has_overlap_matrix"] is True
    expected_v_hole = 0.5 * abs(-0.210 - (-0.214)) * cm.HARTREE_TO_EV * 1000.0
    expected_v_elec = 0.5 * abs(-0.080 - (-0.085)) * cm.HARTREE_TO_EV * 1000.0
    assert res["v_esid_hole_mev"] == pytest.approx(expected_v_hole, rel=1e-12)
    assert res["v_esid_elec_mev"] == pytest.approx(expected_v_elec, rel=1e-12)


def test_parse_fchk_properties():
    res = pf.parse_fch(FIXTURES_DIR / "mol_sample.fchk")
    assert res["formula"] == "C2HO"
    assert res["natoms"] == 4
    assert res["homo_ev"] == pytest.approx(-0.20 * pf.HARTREE_TO_EV)
    assert res["lumo_ev"] == pytest.approx(-0.10 * pf.HARTREE_TO_EV)
    assert res["gap_ev"] == pytest.approx(0.10 * pf.HARTREE_TO_EV)
    assert res["dipole_D"] == pytest.approx(pf.AU_TO_DEBYE)
    expected_vol = (2.0 * pf.BOHR_TO_ANG + 3.4) * (4.0 * pf.BOHR_TO_ANG + 3.4) * (1.0 * pf.BOHR_TO_ANG + 3.4)
    assert res["vdw_box_vol_A3"] == pytest.approx(expected_vol)


def test_gen_g16_workflow_cli(work_dir: Path):
    # TD-DFT
    subprocess.run(
        [
            sys.executable,
            str(SCRIPTS_DIR / "gen_g16_workflow.py"),
            "--type",
            "tddft",
            "--xyz",
            str(FIXTURES_DIR / "mol_sample.xyz"),
            "--outdir",
            str(work_dir),
            "--func",
            "cam-b3lyp",
            "--basis",
            "def2SVP",
            "--solvent",
            "chloroform",
        ],
        check=True,
    )
    td_gjf = (work_dir / "mol_sample_tddft.gjf").read_text(encoding="utf-8")
    assert "iop(9/40=4)" in td_gjf
    assert "scrf=(smd,solvent=chloroform)" in td_gjf

    # 4-point reorg
    subprocess.run(
        [
            sys.executable,
            str(SCRIPTS_DIR / "gen_g16_workflow.py"),
            "--type",
            "reorg",
            "--xyz",
            str(FIXTURES_DIR / "mol_sample.xyz"),
            "--outdir",
            str(work_dir),
            "--carrier",
            "hole",
        ],
        check=True,
    )
    step4 = (work_dir / "mol_sample_4_neu_at_cat.gjf").read_text(encoding="utf-8")
    assert "%oldchk=mol_sample_3_cat_opt.chk" in step4
    assert "geom=check" in step4

    # Dimer coupling
    subprocess.run(
        [
            sys.executable,
            str(SCRIPTS_DIR / "gen_g16_workflow.py"),
            "--type",
            "coupling",
            "--xyz",
            str(FIXTURES_DIR / "dimer_sample.xyz"),
            "--split",
            "3",
            "--outdir",
            str(work_dir),
        ],
        check=True,
    )
    dimer_gjf = (work_dir / "dimer_sample_dimerAB.gjf").read_text(encoding="utf-8")
    assert "nosymm pop=full iop(3/33=1)" in dimer_gjf
