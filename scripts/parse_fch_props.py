#!/usr/bin/env python3
"""
纯 Python（零第三方依赖）批量读取 Gaussian .fchk/.fch 文件，提取：
- 分子式、原子数、净电荷、自旋多重度
- SCF 能量 (Hartree)
- HOMO / LUMO / 能隙 Gap (eV)
- 偶极矩三分量与总模长 (Debye)
- 分子三维包围盒跨度 (Å) 与外接范德华包围盒体积估算 (Å³)

用法:
  python3 parse_fch_props.py mol.fchk
  python3 parse_fch_props.py ./fchk_dir --recurse --csv summary.csv
"""

import argparse
import csv
import math
import re
import sys
from collections import Counter
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HARTREE_TO_EV = 27.211386245988
AU_TO_DEBYE = 2.541746473
BOHR_TO_ANG = 0.529177210903

ELEMENTS = {
    1: "H", 2: "He", 3: "Li", 4: "Be", 5: "B", 6: "C", 7: "N", 8: "O", 9: "F", 10: "Ne",
    11: "Na", 12: "Mg", 13: "Al", 14: "Si", 15: "P", 16: "S", 17: "Cl", 18: "Ar",
    19: "K", 20: "Ca", 21: "Sc", 22: "Ti", 23: "V", 24: "Cr", 25: "Mn", 26: "Fe",
    27: "Co", 28: "Ni", 29: "Cu", 30: "Zn", 31: "Ga", 32: "Ge", 33: "As", 34: "Se",
    35: "Br", 36: "Kr", 37: "Rb", 38: "Sr", 39: "Y", 40: "Zr", 41: "Nb", 42: "Mo",
    43: "Tc", 44: "Ru", 45: "Rh", 46: "Pd", 47: "Ag", 48: "Cd", 49: "In", 50: "Sn",
    51: "Sb", 52: "Te", 53: "I", 54: "Xe", 55: "Cs", 56: "Ba", 57: "La", 58: "Ce",
    59: "Pr", 60: "Nd", 61: "Pm", 62: "Sm", 63: "Eu", 64: "Gd", 65: "Tb", 66: "Dy",
    67: "Ho", 68: "Er", 69: "Tm", 70: "Yb", 71: "Lu", 72: "Hf", 73: "Ta", 74: "W",
    75: "Re", 76: "Os", 77: "Ir", 78: "Pt", 79: "Au", 80: "Hg", 81: "Tl", 82: "Pb",
    83: "Bi", 84: "Po", 85: "At", 86: "Rn", 87: "Fr", 88: "Ra", 89: "Ac", 90: "Th",
    91: "Pa", 92: "U", 93: "Np", 94: "Pu", 95: "Am", 96: "Cm", 97: "Bk", 98: "Cf",
    99: "Es", 100: "Fm", 101: "Md", 102: "No", 103: "Lr", 104: "Rf", 105: "Db",
    106: "Sg", 107: "Bh", 108: "Hs", 109: "Mt", 110: "Ds", 111: "Rg", 112: "Cn",
    113: "Nh", 114: "Fl", 115: "Mc", 116: "Lv", 117: "Ts", 118: "Og",
}


def parse_fch(path: Path) -> dict:
    text = path.read_text(errors="ignore")
    lines = text.splitlines()

    def get_scalar(prefix: str, cast):
        for ln in lines:
            if ln.startswith(prefix):
                return cast(ln.split()[-1])
        return None

    def get_array(prefix: str, cast):
        for i, ln in enumerate(lines):
            if ln.startswith(prefix):
                m = re.search(r"N=\s*(\d+)", ln)
                if not m:
                    return []
                n = int(m.group(1))
                vals = []
                j = i + 1
                while len(vals) < n and j < len(lines):
                    vals.extend(cast(x) for x in lines[j].split())
                    j += 1
                return vals[:n]
        return []

    charge = get_scalar("Charge", int)
    mult = get_scalar("Multiplicity", int)
    n_alpha = get_scalar("Number of alpha electrons", int)
    scf_e = get_scalar("SCF Energy", float)
    z_nums = get_array("Atomic numbers", int)
    coords_bohr = get_array("Current cartesian coordinates", float)
    alpha_e = get_array("Alpha Orbital Energies", float)
    dipole_au = get_array("Dipole Moment", float)

    cnt = Counter(ELEMENTS.get(z, f"Z{z}") for z in z_nums)
    formula_order = ["C", "H"] + sorted(k for k in cnt if k not in ("C", "H"))
    formula = "".join(f"{el}{cnt[el] if cnt[el] > 1 else ''}" for el in formula_order if cnt[el])

    homo_ev = lumo_ev = gap_ev = None
    if alpha_e and n_alpha and n_alpha <= len(alpha_e):
        homo_ev = alpha_e[n_alpha - 1] * HARTREE_TO_EV
        if n_alpha < len(alpha_e):
            lumo_ev = alpha_e[n_alpha] * HARTREE_TO_EV
            gap_ev = lumo_ev - homo_ev

    dip_x = dip_y = dip_z = dip_tot = None
    if len(dipole_au) == 3:
        dip_x, dip_y, dip_z = (v * AU_TO_DEBYE for v in dipole_au)
        dip_tot = math.sqrt(dip_x**2 + dip_y**2 + dip_z**2)

    lx = ly = lz = box_vol = None
    if len(coords_bohr) >= 3 and len(coords_bohr) % 3 == 0:
        xs = [coords_bohr[k] * BOHR_TO_ANG for k in range(0, len(coords_bohr), 3)]
        ys = [coords_bohr[k + 1] * BOHR_TO_ANG for k in range(0, len(coords_bohr), 3)]
        zs = [coords_bohr[k + 2] * BOHR_TO_ANG for k in range(0, len(coords_bohr), 3)]
        lx, ly, lz = max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)
        box_vol = (lx + 3.4) * (ly + 3.4) * (lz + 3.4)

    return {
        "name": path.stem,
        "file": str(path),
        "formula": formula,
        "natoms": len(z_nums),
        "charge": charge,
        "mult": mult,
        "scf_hartree": scf_e,
        "homo_ev": homo_ev,
        "lumo_ev": lumo_ev,
        "gap_ev": gap_ev,
        "dipole_D": dip_tot,
        "dip_x_D": dip_x,
        "dip_y_D": dip_y,
        "dip_z_D": dip_z,
        "span_x_A": lx,
        "span_y_A": ly,
        "span_z_A": lz,
        "vdw_box_vol_A3": box_vol,
    }


def fmt(v, nd=4):
    return "" if v is None else f"{v:.{nd}f}"


def main():
    ap = argparse.ArgumentParser(description="批量解析 Gaussian .fchk/.fch 的能级、能隙、偶极矩与分子尺寸")
    ap.add_argument("target", help="单个 .fchk/.fch 文件或包含它们的目录")
    ap.add_argument("--recurse", action="store_true", help="递归扫描子目录")
    ap.add_argument("--csv", dest="out_csv", help="可选：导出汇总 CSV 路径")
    args = ap.parse_args()

    p = Path(args.target)
    if p.is_file():
        files = [p]
    elif p.is_dir():
        pat = "**/*" if args.recurse else "*"
        files = sorted(f for f in p.glob(pat) if f.is_file() and f.suffix.lower() in (".fch", ".fchk"))
    else:
        raise SystemExit(f"[错误] 路径不存在: {p}")

    if not files:
        raise SystemExit("[提示] 未找到 .fch / .fchk 文件。")

    rows = [parse_fch(f) for f in files]
    header = f"{'Name':<20} {'Formula':<14} {'HOMO(eV)':>9} {'LUMO(eV)':>9} {'Gap(eV)':>8} {'Dipole(D)':>10} {'Box(A3)':>9}"
    print(header)
    print("-" * len(header))
    for r in rows:
        print(
            f"{r['name'][:20]:<20} {r['formula'][:14]:<14} "
            f"{fmt(r['homo_ev'],3):>9} {fmt(r['lumo_ev'],3):>9} {fmt(r['gap_ev'],3):>8} "
            f"{fmt(r['dipole_D'],3):>10} {fmt(r['vdw_box_vol_A3'],1):>9}"
        )

    if args.out_csv:
        with open(args.out_csv, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        print(f"\n[OK] 已写出汇总表: {args.out_csv}（共 {len(rows)} 个分子）")


if __name__ == "__main__":
    main()
