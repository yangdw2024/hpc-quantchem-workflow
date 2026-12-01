#!/usr/bin/env python3
"""
Gaussian 16, Multiwfn, and Marcus Charge-Transfer Post-Processing Toolkit (zero deps).

Subcommands & importable API:
  1. tddft    : Parse TD-DFT .log (excitation energies, wavelengths, f, |mu|, transitions)
  2. optfreq  : Parse Opt+Freq .log (SCF energy, imaginary freqs, ZPE/Gibbs, Link error diagnosis)
  3. reorg    : Compute 4-point internal reorganization energy lambda1, lambda2, lambda_in
  4. coupling : Validate dimer coupling .log (IOp(3/33=1)/Overlap) & ESID coupling estimate
  5. marcus   : Semi-classical Marcus charge-transfer/recombination rate k and lifetime tau
  6. multiwfn : Parse Multiwfn batch output (ESP surface, charges, MPP/SDP, Hole-Electron)
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HARTREE_TO_EV = 27.211386245988
AU_TO_DEBYE = 2.541746473
HBAR_EV_S = 6.582119569e-16      # Reduced Planck constant (eV*s)
KB_EV_K = 8.617333262e-5         # Boltzmann constant (eV/K)

LINK_ERROR_HINTS = {
    "l9999": "Optimization failed to converge within MaxCycle; check geometry, restart from last step, or try opt=calcfc.",
    "l502": "SCF convergence failure; try scf=(xqc,maxcycle=256) or scf=yqc.",
    "l301": "Basis set or route/charge/multiplicity error; verify charge, spin multiplicity, and basis syntax.",
    "l103": "Internal coordinate (Berny) step failure; try opt=cartesian or geom=allcheck with slightly perturbed geometry.",
    "l913": "TD-DFT / excited-state diagonalization failure; increase maxcycles or check initial guess.",
}


def extract_last_scf_from_text(text: str) -> tuple[float, bool]:
    """Return (last_scf_hartree, normal_termination) from Gaussian log text."""
    matches = re.findall(r"SCF Done:\s+E\([^)]+\)\s*=\s*(-?\d+\.\d+)", text)
    if not matches:
        raise ValueError("No 'SCF Done' energy found in Gaussian log.")
    return float(matches[-1]), ("Normal termination" in text)


def extract_last_scf(log_path: Path) -> float:
    text = log_path.read_text(encoding="utf-8", errors="ignore")
    scf_e, normal = extract_last_scf_from_text(text)
    if not normal:
        print(f"[警告] {log_path.name} 未检测到 Normal termination，请确认是否已收敛！")
    return scf_e


def compute_reorg(
    e0_q0: float,
    eion_q0: float,
    eion_qion: float,
    e0_qion: float,
) -> dict[str, float]:
    """Compute 4-point internal reorganization energy in Hartree, eV, and meV."""
    lam1_au = eion_q0 - eion_qion
    lam2_au = e0_qion - e0_q0
    lam_tot_au = lam1_au + lam2_au
    return {
        "e0_q0_ha": e0_q0,
        "eion_q0_ha": eion_q0,
        "eion_qion_ha": eion_qion,
        "e0_qion_ha": e0_qion,
        "lambda1_ha": lam1_au,
        "lambda2_ha": lam2_au,
        "lambda_in_ha": lam_tot_au,
        "lambda1_ev": lam1_au * HARTREE_TO_EV,
        "lambda2_ev": lam2_au * HARTREE_TO_EV,
        "lambda_in_ev": lam_tot_au * HARTREE_TO_EV,
        "lambda1_mev": lam1_au * HARTREE_TO_EV * 1000.0,
        "lambda2_mev": lam2_au * HARTREE_TO_EV * 1000.0,
        "lambda_in_mev": lam_tot_au * HARTREE_TO_EV * 1000.0,
    }


def compute_marcus(
    v_mev: float,
    lam_in_ev: float,
    dg_ev: float,
    lam_out_ev: float = 0.0,
    temp_k: float = 298.15,
) -> dict[str, Any]:
    """Compute semi-classical Marcus electron-transfer / recombination rate."""
    lam_tot = lam_in_ev + lam_out_ev
    if lam_tot <= 0.0:
        raise ValueError("Total reorganization energy (lam_in + lam_out) must be > 0.")
    if temp_k <= 0.0:
        raise ValueError("Temperature T must be > 0 K.")

    v_ev = v_mev / 1000.0
    kbt = KB_EV_K * temp_k
    barrier = ((dg_ev + lam_tot) ** 2) / (4.0 * lam_tot)
    prefactor = (2.0 * math.pi / HBAR_EV_S) * (v_ev ** 2) / math.sqrt(4.0 * math.pi * lam_tot * kbt)
    rate = prefactor * math.exp(-barrier / kbt)
    tau_s = (1.0 / rate) if rate > 0.0 else float("inf")
    return {
        "v_mev": v_mev,
        "v_ev": v_ev,
        "lam_in_ev": lam_in_ev,
        "lam_out_ev": lam_out_ev,
        "lam_tot_ev": lam_tot,
        "dg_ev": dg_ev,
        "temp_k": temp_k,
        "kbt_ev": kbt,
        "barrier_ev": barrier,
        "prefactor_s_inv": prefactor,
        "rate_s_inv": rate,
        "tau_s": tau_s,
        "tau_ps": tau_s * 1e12,
        "tau_ns": tau_s * 1e9,
        "is_inverted_region": (dg_ev + lam_tot) < 0.0,
    }


def parse_tddft_log(text: str, max_states: int = 15) -> list[dict[str, Any]]:
    """Parse Gaussian TD-DFT log text into structured excited-state records."""
    tdm_map: dict[int, tuple[float, float]] = {}
    m_blk = re.search(
        r"Ground to excited state transition electric dipole moments \(Au\):(.*?)(?:Ground to excited state transition velocity|Ground to excited state transition magnetic)",
        text,
        re.DOTALL,
    )
    if m_blk:
        for ln in m_blk.group(1).splitlines():
            m = re.match(
                r"^\s*(\d+)\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)\s+(\d+\.\d+)\s+(\d+\.\d+)",
                ln,
            )
            if m:
                st = int(m.group(1))
                dip_s = float(m.group(5))
                mu_au = math.sqrt(max(dip_s, 0.0))
                tdm_map[st] = (mu_au, mu_au * AU_TO_DEBYE)

    states = re.finditer(
        r"Excited State\s+(\d+):\s+([^\s]+)\s+(-?\d+\.\d+)\s+eV\s+(-?\d+\.\d+)\s+nm\s+f=(\d+\.\d+)\s+<S\*\*2>=(\d+\.\d+)(.*?)(?=\n\s*Excited State|\n\s*SavETr|\n\s*Leave Link|\Z)",
        text,
        re.DOTALL,
    )

    results: list[dict[str, Any]] = []
    for m in states:
        st = int(m.group(1))
        if st > max_states:
            break
        trans = re.findall(r"(\d+\s*->\s*\d+)\s+(-?\d+\.\d+)", m.group(7))
        trans_sorted = sorted(trans, key=lambda x: abs(float(x[1])), reverse=True)[:2]
        top_transitions = [
            {
                "orbital_pair": t.replace(" ", ""),
                "coeff": float(c),
                "weight_pct": 2.0 * (float(c) ** 2) * 100.0,
            }
            for t, c in trans_sorted
        ]
        results.append(
            {
                "state": st,
                "symmetry": m.group(2),
                "energy_ev": float(m.group(3)),
                "wavelength_nm": float(m.group(4)),
                "oscillator_strength": float(m.group(5)),
                "s2": float(m.group(6)),
                "mu_au": tdm_map[st][0] if st in tdm_map else None,
                "mu_debye": tdm_map[st][1] if st in tdm_map else None,
                "main_transitions": top_transitions,
            }
        )
    return results


def parse_optfreq_log(text: str) -> dict[str, Any]:
    """Parse Gaussian Opt/Freq log for convergence, frequencies, thermochemistry, and Link errors."""
    normal = "Normal termination" in text
    error_term = "Error termination" in text

    error_link = None
    error_hint = None
    if error_term:
        m_err = re.search(r"Error termination via [^\n]*?([lL]\d+)\.exe|Error termination request processed by link\s+(\d+)", text)
        if m_err:
            raw_code = m_err.group(1) or f"l{m_err.group(2)}"
            error_link = raw_code.lower()
            error_hint = LINK_ERROR_HINTS.get(error_link, "Check Gaussian .log tail for detailed error message.")

    scf_matches = re.findall(r"SCF Done:\s+E\([^)]+\)\s*=\s*(-?\d+\.\d+)", text)
    scf_ha = float(scf_matches[-1]) if scf_matches else None

    freqs: list[float] = []
    for line in text.splitlines():
        if "Frequencies --" in line:
            after = line.split("--", 1)[1]
            freqs.extend(float(tok) for tok in re.findall(r"-?\d+\.\d+", after))

    imag_freqs = [f for f in freqs if f < 0.0]

    def _thermo(pat: str) -> float | None:
        m = re.search(pat, text)
        return float(m.group(1)) if m else None

    zpe_ha = _thermo(r"Zero-point correction=\s*(-?\d+\.\d+)")
    gibbs_corr_ha = _thermo(r"Thermal correction to Gibbs Free Energy=\s*(-?\d+\.\d+)")
    gibbs_free_ha = _thermo(r"Sum of electronic and thermal Free Energies=\s*(-?\d+\.\d+)")

    return {
        "normal_termination": normal,
        "error_termination": error_term,
        "error_link": error_link,
        "error_diagnosis": error_hint,
        "optimization_converged": ("Optimization completed." in text),
        "scf_hartree": scf_ha,
        "frequencies_cm1": freqs,
        "imaginary_frequencies_cm1": imag_freqs,
        "n_imaginary": len(imag_freqs),
        "lowest_freq_cm1": min(freqs) if freqs else None,
        "is_minimum": (len(freqs) > 0 and len(imag_freqs) == 0 and normal),
        "zpe_hartree": zpe_ha,
        "gibbs_corr_hartree": gibbs_corr_ha,
        "gibbs_free_hartree": gibbs_free_ha,
    }


def parse_coupling_log(dimer_text: str) -> dict[str, Any]:
    """Validate Gaussian dimer coupling log and compute symmetric-dimer ESID estimates."""
    normal = "Normal termination" in dimer_text
    has_nosymm = bool(re.search(r"\bnosymm\b", dimer_text, re.IGNORECASE))
    has_pop_full = bool(re.search(r"\bpop\s*=\s*full\b", dimer_text, re.IGNORECASE))
    has_iop_overlap = bool(re.search(r"iop\(\s*3/33\s*=\s*1\s*\)", dimer_text, re.IGNORECASE))
    has_overlap_block = "*** Overlap ***" in dimer_text

    occ_vals: list[float] = []
    virt_vals: list[float] = []
    for line in dimer_text.splitlines():
        if "Alpha  occ. eigenvalues --" in line:
            after = line.split("--", 1)[1]
            occ_vals.extend(float(x) for x in re.findall(r"-?\d+\.\d+", after))
        elif "Alpha virt. eigenvalues --" in line:
            after = line.split("--", 1)[1]
            virt_vals.extend(float(x) for x in re.findall(r"-?\d+\.\d+", after))

    homo_ha = occ_vals[-1] if occ_vals else None
    homo_m1_ha = occ_vals[-2] if len(occ_vals) >= 2 else None
    lumo_ha = virt_vals[0] if virt_vals else None
    lumo_p1_ha = virt_vals[1] if len(virt_vals) >= 2 else None

    v_hole_mev = None
    if homo_ha is not None and homo_m1_ha is not None:
        v_hole_mev = 0.5 * abs(homo_ha - homo_m1_ha) * HARTREE_TO_EV * 1000.0

    v_elec_mev = None
    if lumo_ha is not None and lumo_p1_ha is not None:
        v_elec_mev = 0.5 * abs(lumo_p1_ha - lumo_ha) * HARTREE_TO_EV * 1000.0

    return {
        "normal_termination": normal,
        "has_nosymm": has_nosymm,
        "has_pop_full": has_pop_full,
        "has_iop_3_33_1": has_iop_overlap,
        "has_overlap_matrix": has_overlap_block,
        "ready_for_dipro": all([normal, has_nosymm, has_pop_full, has_iop_overlap, has_overlap_block]),
        "homo_ha": homo_ha,
        "homo_m1_ha": homo_m1_ha,
        "lumo_ha": lumo_ha,
        "lumo_p1_ha": lumo_p1_ha,
        "v_esid_hole_mev": v_hole_mev,
        "v_esid_elec_mev": v_elec_mev,
    }


def parse_multiwfn_output(text: str, task: str = "auto") -> dict[str, Any]:
    """Parse Multiwfn_noGUI text logs for ESP, charges, MPP/SDP, or Hole-Electron indices."""
    detected = task
    if detected == "auto":
        if "Molecular polarity index (MPI)" in text or "Overall surface area:" in text:
            detected = "esp"
        elif "Molecular planarity parameter (MPP)" in text:
            detected = "mpp"
        elif "D index:" in text or "Sr index:" in text:
            detected = "hole_elec"
        elif re.search(r"Atom\s+\d+\s*\(\s*[A-Za-z]+\s*\)\s*:\s*-?\d+\.\d+", text):
            detected = "charges"

    def _flt(pat: str) -> float | None:
        m = re.search(pat, text)
        return float(m.group(1)) if m else None

    if detected == "esp":
        return {
            "task": "esp",
            "volume_a3": _flt(r"Volume:\s*[\d.]+\s*Bohr\^3\s*\(\s*([\d.]+)\s*Angstrom\^3"),
            "surface_area_a2": _flt(r"Overall surface area:\s*[\d.]+\s*Bohr\^2\s*\(\s*([\d.]+)\s*Angstrom\^2"),
            "pos_area_a2": _flt(r"Positive surface area:\s*[\d.]+\s*Bohr\^2\s*\(\s*([\d.]+)\s*Angstrom\^2"),
            "neg_area_a2": _flt(r"Negative surface area:\s*[\d.]+\s*Bohr\^2\s*\(\s*([\d.]+)\s*Angstrom\^2"),
            "min_esp_kcal": _flt(r"Minimal value:\s*(-?[\d.]+)\s*kcal/mol"),
            "max_esp_kcal": _flt(r"Maximal value:\s*(-?[\d.]+)\s*kcal/mol"),
            "avg_esp_kcal": _flt(r"Overall average value:.*?\(\s*(-?[\d.]+)\s*kcal/mol"),
            "mpi_kcal": _flt(r"Molecular polarity index \(MPI\):\s*[\d.]+\s*eV\s*\(\s*([\d.]+)\s*kcal/mol"),
            "pi_kcal": _flt(r"Internal charge separation \(Pi\):\s*[\d.]+\s*a\.u\.\s*\(\s*([\d.]+)\s*kcal/mol"),
            "nu": _flt(r"Balance of charges \(nu\):\s*([\d.]+)"),
        }

    if detected == "mpp":
        return {
            "task": "mpp",
            "mpp_a": _flt(r"Molecular planarity parameter \(MPP\) is\s*([\d.]+)\s*Angstrom"),
            "sdp_a": _flt(r"Span of deviation from plane \(SDP\) is\s*([\d.]+)\s*Angstrom"),
        }

    if detected == "hole_elec":
        return {
            "task": "hole_elec",
            "d_index_a": _flt(r"D index:\s*([\d.]+)\s*Angstrom"),
            "sr_index": _flt(r"Sr index:\s*([\d.]+)"),
            "h_index_a": _flt(r"H index:\s*([\d.]+)\s*Angstrom"),
            "t_index_a": _flt(r"t index:\s*(-?[\d.]+)\s*Angstrom"),
            "hdi": _flt(r"HDI:\s*([\d.]+)"),
            "edi": _flt(r"EDI:\s*([\d.]+)"),
        }

    if detected == "charges":
        atoms: list[dict[str, Any]] = []
        for m in re.finditer(r"Atom\s+(\d+)\s*\(\s*([A-Za-z]+)\s*\)\s*:\s*(-?\d+\.\d+)", text):
            atoms.append({"index": int(m.group(1)), "element": m.group(2), "charge": float(m.group(3))})
        total = sum(a["charge"] for a in atoms) if atoms else None
        return {"task": "charges", "atoms": atoms, "total_charge": total}

    return {"task": detected}


def cmd_reorg(args: argparse.Namespace) -> None:
    res = compute_reorg(
        extract_last_scf(Path(args.e0_q0)),
        extract_last_scf(Path(args.eion_q0)),
        extract_last_scf(Path(args.eion_qion)),
        extract_last_scf(Path(args.e0_qion)),
    )
    print("=== 四点法内重组能计算结果 ===")
    print(f"E0(Q0)      = {res['e0_q0_ha']:16.8f} Hartree  ({args.e0_q0})")
    print(f"Eion(Q0)    = {res['eion_q0_ha']:16.8f} Hartree  ({args.eion_q0})")
    print(f"Eion(Qion)  = {res['eion_qion_ha']:16.8f} Hartree  ({args.eion_qion})")
    print(f"E0(Qion)    = {res['e0_qion_ha']:16.8f} Hartree  ({args.e0_qion})")
    print("-" * 55)
    print(f"λ1 (离子态弛豫) = {res['lambda1_ha']:.6f} Ha = {res['lambda1_ev']:.4f} eV = {res['lambda1_mev']:.2f} meV")
    print(f"λ2 (中性态弛豫) = {res['lambda2_ha']:.6f} Ha = {res['lambda2_ev']:.4f} eV = {res['lambda2_mev']:.2f} meV")
    print(f"λ_in (总内重组能)= {res['lambda_in_ha']:.6f} Ha = {res['lambda_in_ev']:.4f} eV = {res['lambda_in_mev']:.2f} meV")


def cmd_tddft(args: argparse.Namespace) -> None:
    text = Path(args.log).read_text(encoding="utf-8", errors="ignore")
    rows = parse_tddft_log(text, max_states=args.max_states)
    print(f"{'State':<6} {'Sym':<10} {'E(eV)':>8} {'λ(nm)':>8} {'f':>8} {'|μ|(D)':>8}  Main Transitions")
    print("-" * 82)
    for r in rows:
        mu_d = f"{r['mu_debye']:.3f}" if r["mu_debye"] is not None else "N/A"
        trans_str = "; ".join(f"{t['orbital_pair']} ({t['weight_pct']:.1f}%)" for t in r["main_transitions"])
        print(
            f"S{r['state']:<5d} {r['symmetry']:<10} {r['energy_ev']:8.4f} "
            f"{r['wavelength_nm']:8.2f} {r['oscillator_strength']:8.4f} {mu_d:>8}  {trans_str}"
        )
    if not rows:
        print("[提示] 未找到 Excited State 段落，请确认输入为 Gaussian TD-DFT .log 文件。")


def cmd_optfreq(args: argparse.Namespace) -> None:
    res = parse_optfreq_log(Path(args.log).read_text(encoding="utf-8", errors="ignore"))
    print(json.dumps(res, ensure_ascii=False, indent=2))


def cmd_coupling(args: argparse.Namespace) -> None:
    res = parse_coupling_log(Path(args.dimer_log).read_text(encoding="utf-8", errors="ignore"))
    print(json.dumps(res, ensure_ascii=False, indent=2))


def cmd_multiwfn(args: argparse.Namespace) -> None:
    res = parse_multiwfn_output(Path(args.log).read_text(encoding="utf-8", errors="ignore"), task=args.task)
    print(json.dumps(res, ensure_ascii=False, indent=2))


def cmd_marcus(args: argparse.Namespace) -> None:
    try:
        res = compute_marcus(args.V, args.lam_in, args.dG, args.lam_out, args.T)
    except ValueError as exc:
        raise SystemExit(f"[错误] {exc}") from exc

    print("=== 半经典 Marcus 电荷转移/复合速率计算 ===")
    print(f"电子耦合 |V|     = {res['v_mev']:.4f} meV ({res['v_ev']:.6f} eV)")
    print(f"总重组能 λ       = {res['lam_tot_ev']:.4f} eV  (λ_in={res['lam_in_ev']:.4f} + λ_out={res['lam_out_ev']:.4f} eV)")
    print(f"吉布斯自由能 ΔG  = {res['dg_ev']:.4f} eV")
    print(f"温度 T           = {res['temp_k']:.2f} K  (k_B T = {res['kbt_ev']:.5f} eV)")
    print("-" * 55)
    print(f"活化能垒 ΔG#     = {res['barrier_ev']:.4f} eV")
    print(f"反应速率 k       = {res['rate_s_inv']:.4e} s^-1")
    print(f"特征时间 τ = 1/k = {res['tau_ps']:.4e} ps  ({res['tau_ns']:.4e} ns)")
    if res["is_inverted_region"]:
        print("[注] |ΔG| > λ，当前处于 Marcus 倒转区（Inverted Region，典型电荷复合区）。")


def main() -> None:
    ap = argparse.ArgumentParser(description="Gaussian TD-DFT / OptFreq / 四点重组能 / 二聚体耦合 / Marcus 速率 / Multiwfn 工具")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_td = sub.add_parser("tddft", help="解析 TD-DFT .log 的激发能、波长、振子强度与跃迁偶极矩")
    p_td.add_argument("log", help="Gaussian TD-DFT .log 文件")
    p_td.add_argument("--max-states", type=int, default=15, help="最多显示前 N 个激发态（默认 15）")
    p_td.set_defaults(func=cmd_tddft)

    p_opt = sub.add_parser("optfreq", help="解析 Opt/Freq .log 收敛性、虚频、热力学量与 Link 错误诊断")
    p_opt.add_argument("log", help="Gaussian Opt/Freq .log 文件")
    p_opt.set_defaults(func=cmd_optfreq)

    p_r = sub.add_parser("reorg", help="从 4 个 .log 自动计算 4 点法内重组能 λ_in")
    p_r.add_argument("--e0-q0", required=True, help="中性分子在中性优化构型下的单点 .log")
    p_r.add_argument("--eion-q0", required=True, help="离子态在中性优化构型下的垂直单点 .log")
    p_r.add_argument("--eion-qion", required=True, help="离子态几何优化后的 .log")
    p_r.add_argument("--e0-qion", required=True, help="中性分子在离子优化构型下的单点 .log")
    p_r.set_defaults(func=cmd_reorg)

    p_c = sub.add_parser("coupling", help="校验二聚体耦合 .log (IOp 3/33=1) 并估算 ESID 电子耦合")
    p_c.add_argument("dimer_log", help="Gaussian 二聚体耦合 .log 文件")
    p_c.set_defaults(func=cmd_coupling)

    p_m = sub.add_parser("marcus", help="按 Marcus 公式计算电荷转移/复合速率 k 与寿命 τ")
    p_m.add_argument("--V", type=float, required=True, help="电子耦合 |V|，单位 meV")
    p_m.add_argument("--lam-in", type=float, required=True, help="内重组能 λ_in，单位 eV")
    p_m.add_argument("--lam-out", type=float, default=0.0, help="外重组能 λ_out，单位 eV（默认 0）")
    p_m.add_argument("--dG", type=float, required=True, help="驱动力 ΔG，单位 eV（放能为负值）")
    p_m.add_argument("--T", type=float, default=298.15, help="温度 T，单位 K（默认 298.15）")
    p_m.set_defaults(func=cmd_marcus)

    p_mw = sub.add_parser("multiwfn", help="解析 Multiwfn_noGUI 输出日志 (ESP/电荷/MPP/电子-空穴)")
    p_mw.add_argument("log", help="Multiwfn 输出 .out/.log 文件")
    p_mw.add_argument("--task", default="auto", choices=["auto", "esp", "charges", "mpp", "hole_elec"])
    p_mw.set_defaults(func=cmd_multiwfn)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
