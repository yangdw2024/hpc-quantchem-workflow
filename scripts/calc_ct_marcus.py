#!/usr/bin/env python3
"""
Gaussian 激发态 & 电荷转移/复合（Marcus 理论）后处理工具（零第三方依赖）
子命令:
  1. tddft  : 解析 TD-DFT .log，提取激发能 (eV)、波长 (nm)、振子强度 f、跃迁电偶极矩 (Debye) 与主要跃迁
  2. reorg  : 从 4 个 .log 自动提取 SCF 能量，按 4 点法计算内重组能 λ1、λ2、λ_in (eV / meV)
  3. marcus : 按半经典 Marcus 公式计算电荷转移速率 k_CT / 电荷复合速率 k_CR (s^-1) 与寿命 τ (ps / ns)

用法示例:
  python3 calc_ct_marcus.py tddft mol_tddft.log
  python3 calc_ct_marcus.py reorg --e0-q0 1.log --eion-q0 2.log --eion-qion 3.log --e0-qion 4.log
  python3 calc_ct_marcus.py marcus --V 15.2 --lam-in 0.25 --lam-out 0.30 --dG -0.45 --T 298.15
"""

import argparse
import math
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HARTREE_TO_EV = 27.211386245988
AU_TO_DEBYE = 2.541746473
HBAR_EV_S = 6.582119569e-16      # 约化普朗克常数 (eV·s)
KB_EV_K = 8.617333262e-5         # 玻尔兹曼常数 (eV/K)


def extract_last_scf(log_path: Path) -> float:
    text = log_path.read_text(errors="ignore")
    matches = re.findall(r"SCF Done:\s+E\([^)]+\)\s*=\s*(-?\d+\.\d+)", text)
    if not matches:
        raise SystemExit(f"[错误] 未在 {log_path} 中找到 SCF Done 能量")
    if "Normal termination" not in text:
        print(f"[警告] {log_path.name} 未检测到 Normal termination，请确认是否已收敛！")
    return float(matches[-1])


def cmd_reorg(args):
    e0_q0 = extract_last_scf(Path(args.e0_q0))
    eion_q0 = extract_last_scf(Path(args.eion_q0))
    eion_qion = extract_last_scf(Path(args.eion_qion))
    e0_qion = extract_last_scf(Path(args.e0_qion))

    lam1_au = eion_q0 - eion_qion
    lam2_au = e0_qion - e0_q0
    lam_tot_au = lam1_au + lam2_au

    print("=== 四点法内重组能计算结果 ===")
    print(f"E0(Q0)      = {e0_q0:16.8f} Hartree  ({args.e0_q0})")
    print(f"Eion(Q0)    = {eion_q0:16.8f} Hartree  ({args.eion_q0})")
    print(f"Eion(Qion)  = {eion_qion:16.8f} Hartree  ({args.eion_qion})")
    print(f"E0(Qion)    = {e0_qion:16.8f} Hartree  ({args.e0_qion})")
    print("-" * 55)
    print(f"λ1 (离子态弛豫) = {lam1_au:.6f} Ha = {lam1_au * HARTREE_TO_EV:.4f} eV = {lam1_au * HARTREE_TO_EV * 1000:.2f} meV")
    print(f"λ2 (中性态弛豫) = {lam2_au:.6f} Ha = {lam2_au * HARTREE_TO_EV:.4f} eV = {lam2_au * HARTREE_TO_EV * 1000:.2f} meV")
    print(f"λ_in (总内重组能)= {lam_tot_au:.6f} Ha = {lam_tot_au * HARTREE_TO_EV:.4f} eV = {lam_tot_au * HARTREE_TO_EV * 1000:.2f} meV")


def cmd_tddft(args):
    text = Path(args.log).read_text(errors="ignore")

    tdm_map = {}
    m_blk = re.search(
        r"Ground to excited state transition electric dipole moments \(Au\):(.*?)(?:Ground to excited state transition velocity|Ground to excited state transition magnetic)",
        text,
        re.S,
    )
    if m_blk:
        for ln in m_blk.group(1).splitlines():
            m = re.match(r"^\s*(\d+)\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)\s+(\d+\.\d+)\s+(\d+\.\d+)", ln)
            if m:
                st = int(m.group(1))
                dip_s = float(m.group(5))
                mu_au = math.sqrt(max(dip_s, 0.0))
                tdm_map[st] = (mu_au, mu_au * AU_TO_DEBYE)

    states = re.finditer(
        r"Excited State\s+(\d+):\s+([^\s]+)\s+(-?\d+\.\d+)\s+eV\s+(-?\d+\.\d+)\s+nm\s+f=(\d+\.\d+)\s+<S\*\*2>=(\d+\.\d+)(.*?)(?=\n\s*Excited State|\n\s*SavETr|\n\s*Leave Link|\Z)",
        text,
        re.S,
    )

    print(f"{'State':<6} {'Sym':<10} {'E(eV)':>8} {'λ(nm)':>8} {'f':>8} {'|μ|(D)':>8}  Main Transitions")
    print("-" * 82)
    count = 0
    for m in states:
        st = int(m.group(1))
        if st > args.max_states:
            break
        count += 1
        sym, e_ev, nm, osc = m.group(2), float(m.group(3)), float(m.group(4)), float(m.group(5))
        mu_d = f"{tdm_map[st][1]:.3f}" if st in tdm_map else "N/A"
        trans = re.findall(r"(\d+\s*->\s*\d+)\s+(-?\d+\.\d+)", m.group(7))
        trans_sorted = sorted(trans, key=lambda x: abs(float(x[1])), reverse=True)[:2]
        trans_str = "; ".join(f"{t.replace(' ', '')} ({2*(float(c)**2)*100:.1f}%)" for t, c in trans_sorted)
        print(f"S{st:<5d} {sym:<10} {e_ev:8.4f} {nm:8.2f} {osc:8.4f} {mu_d:>8}  {trans_str}")

    if count == 0:
        print("[提示] 未找到 Excited State 段落，请确认输入为 Gaussian TD-DFT .log 文件。")


def cmd_marcus(args):
    v_ev = args.V / 1000.0
    lam_tot = args.lam_in + args.lam_out
    if lam_tot <= 0:
        raise SystemExit("[错误] 总重组能 λ = λ_in + λ_out 必须大于 0")
    kbt = KB_EV_K * args.T
    dg = args.dG
    barrier = ((dg + lam_tot) ** 2) / (4.0 * lam_tot)
    prefactor = (2.0 * math.pi / HBAR_EV_S) * (v_ev ** 2) / math.sqrt(4.0 * math.pi * lam_tot * kbt)
    rate = prefactor * math.exp(-barrier / kbt)
    tau_s = (1.0 / rate) if rate > 0 else float("inf")

    print("=== 半经典 Marcus 电荷转移/复合速率计算 ===")
    print(f"电子耦合 |V|     = {args.V:.4f} meV ({v_ev:.6f} eV)")
    print(f"总重组能 λ       = {lam_tot:.4f} eV  (λ_in={args.lam_in:.4f} + λ_out={args.lam_out:.4f} eV)")
    print(f"吉布斯自由能 ΔG  = {dg:.4f} eV")
    print(f"温度 T           = {args.T:.2f} K  (k_B T = {kbt:.5f} eV)")
    print("-" * 55)
    print(f"活化能垒 ΔG#     = {barrier:.4f} eV")
    print(f"反应速率 k       = {rate:.4e} s^-1")
    print(f"特征时间 τ = 1/k = {tau_s*1e12:.4e} ps  ({tau_s*1e9:.4e} ns)")
    if dg + lam_tot < 0:
        print("[注] |ΔG| > λ，当前处于 Marcus 倒转区（Inverted Region，典型电荷复合区）。")


def main():
    ap = argparse.ArgumentParser(description="Gaussian TD-DFT / 四点重组能 / Marcus 速率计算工具")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_td = sub.add_parser("tddft", help="解析 TD-DFT .log 的激发能、波长、振子强度与跃迁偶极矩")
    p_td.add_argument("log", help="Gaussian TD-DFT .log 文件")
    p_td.add_argument("--max-states", type=int, default=15, help="最多显示前 N 个激发态（默认 15）")
    p_td.set_defaults(func=cmd_tddft)

    p_r = sub.add_parser("reorg", help="从 4 个 .log 自动计算 4 点法内重组能 λ_in")
    p_r.add_argument("--e0-q0", required=True, help="中性分子在中性优化构型下的单点 .log")
    p_r.add_argument("--eion-q0", required=True, help="离子态在中性优化构型下的垂直单点 .log")
    p_r.add_argument("--eion-qion", required=True, help="离子态几何优化后的 .log")
    p_r.add_argument("--e0-qion", required=True, help="中性分子在离子优化构型下的单点 .log")
    p_r.set_defaults(func=cmd_reorg)

    p_m = sub.add_parser("marcus", help="按 Marcus 公式计算电荷转移/复合速率 k 与寿命 τ")
    p_m.add_argument("--V", type=float, required=True, help="电子耦合 |V|，单位 meV")
    p_m.add_argument("--lam-in", type=float, required=True, help="内重组能 λ_in，单位 eV")
    p_m.add_argument("--lam-out", type=float, default=0.0, help="外重组能 λ_out，单位 eV（默认 0）")
    p_m.add_argument("--dG", type=float, required=True, help="驱动力 ΔG，单位 eV（放能为负值）")
    p_m.add_argument("--T", type=float, default=298.15, help="温度 T，单位 K（默认 298.15）")
    p_m.set_defaults(func=cmd_marcus)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
