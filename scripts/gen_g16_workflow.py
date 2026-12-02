#!/usr/bin/env python3
"""
Sobereva 标准 Gaussian 16 输入文件 (.gjf) 批量生成器（零第三方依赖）
支持从 .xyz 坐标文件一键生成以下工作流输入:
  - optfreq  : 基态几何优化 + 频率（默认 b3lyp/6-31G(d) em=gd3bj）
  - tddft    : TD-DFT 激发态单点（自动加 IOp(9/40=4) 供 Multiwfn 电子-空穴/NTO/TDM 分析）
  - s1opt    : 激发态 S1 几何优化（td=(direct,nstates=6,root=1) opt）
  - reorg    : 内重组能 4 点法全套 4 个 .gjf（支持 hole / electron）
  - coupling : 二聚体电子耦合 V 投影法 3 单点（AB 二聚体含 nosymm pop=full iop(3/33=1) + 单体 A/B）

用法示例:
  python3 gen_g16_workflow.py --type tddft --xyz mol.xyz --func cam-b3lyp --basis "def2SVP" --solvent chloroform
  python3 gen_g16_workflow.py --type reorg --xyz mol.xyz --carrier hole --func b3lyp --basis "6-311G(d,p)"
  python3 gen_g16_workflow.py --type coupling --xyz dimer.xyz --split 42 --func b3lyp --basis "6-31G(d)"
"""

import argparse
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def read_xyz(xyz_path: Path):
    lines = [ln.strip() for ln in xyz_path.read_text(errors="ignore").splitlines() if ln.strip()]
    if len(lines) < 3:
        raise SystemExit(f"[错误] 无效的 xyz 文件: {xyz_path}")
    try:
        natoms = int(lines[0].split()[0])
        coord_lines = lines[2 : 2 + natoms]
    except ValueError:
        coord_lines = lines
    coords = []
    for ln in coord_lines:
        parts = ln.split()
        if len(parts) >= 4:
            coords.append(f"{parts[0]:<4s} {float(parts[1]):14.8f} {float(parts[2]):14.8f} {float(parts[3]):14.8f}")
    if not coords:
        raise SystemExit(f"[错误] 未能从 {xyz_path} 解析出原子坐标")
    return coords


def write_gjf(path: Path, nproc: int, mem: str, chk: str, route: str, title: str, charge: int, mult: int, coords: list[str]):
    content = (
        f"%nprocshared={nproc}\n"
        f"%mem={mem}\n"
        f"%chk={chk}\n"
        f"#p {route}\n\n"
        f"{title}\n\n"
        f"{charge} {mult}\n"
        + "\n".join(coords)
        + "\n\n"
    )
    path.write_text(content, encoding="utf-8", newline="\n")
    print(f"[生成] {path}")


def main():
    ap = argparse.ArgumentParser(description="生成 Sobereva 规范 Gaussian 16 工作流 .gjf 文件")
    ap.add_argument("--type", required=True, choices=["optfreq", "tddft", "s1opt", "reorg", "coupling"])
    ap.add_argument("--xyz", required=True, help="输入结构 .xyz 文件")
    ap.add_argument("--outdir", default=".", help="输出目录（默认当前目录）")
    ap.add_argument("--func", default="b3lyp", help="泛函（默认 b3lyp；TD-DFT 推荐 cam-b3lyp 或 wB97XD）")
    ap.add_argument("--basis", default="6-31G(d)", help="基组（默认 6-31G(d)）")
    ap.add_argument("--disp", default="em=gd3bj", help="色散校正（默认 em=gd3bj；若用 wB97XD 请传空字符串 ''）")
    ap.add_argument("--solvent", default="", help="可选隐式溶剂名（如 chloroform, toluene, acetonitrile）")
    ap.add_argument("--nproc", type=int, default=16, help="核数（默认 16）")
    ap.add_argument("--mem", default="24GB", help="内存（默认 24GB）")
    ap.add_argument("--charge", type=int, default=0, help="默认体系净电荷（默认 0）")
    ap.add_argument("--mult", type=int, default=1, help="默认体系自旋多重度（默认 1）")
    ap.add_argument("--nstates", type=int, default=10, help="TD-DFT 激发态数（默认 10）")
    ap.add_argument("--carrier", choices=["hole", "electron"], default="hole", help="reorg 载流子类型: hole(+1) 或 electron(-1)")
    ap.add_argument("--split", type=int, default=0, help="coupling 模式：单体 A 包含前 N 个原子（其余为单体 B）")
    args = ap.parse_args()

    xyz_path = Path(args.xyz)
    coords = read_xyz(xyz_path)
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    stem = xyz_path.stem

    scrf = f"scrf=(smd,solvent={args.solvent})" if args.solvent else ""
    disp = args.disp.strip()
    base_method = " ".join(x for x in [f"{args.func}/{args.basis}", disp, scrf] if x)

    if args.type == "optfreq":
        route = f"opt freq {base_method}"
        write_gjf(outdir / f"{stem}_optfreq.gjf", args.nproc, args.mem, f"{stem}_optfreq.chk", route, f"{stem} Opt+Freq", args.charge, args.mult, coords)

    elif args.type == "tddft":
        route = f"{base_method} td=(direct,nstates={args.nstates}) iop(9/40=4)"
        write_gjf(outdir / f"{stem}_tddft.gjf", args.nproc, args.mem, f"{stem}_tddft.chk", route, f"{stem} TD-DFT (IOp 9/40=4)", args.charge, args.mult, coords)

    elif args.type == "s1opt":
        route = f"{base_method} td=(direct,nstates=6,root=1) opt"
        write_gjf(outdir / f"{stem}_s1opt.gjf", args.nproc, args.mem, f"{stem}_s1opt.chk", route, f"{stem} S1 Opt", args.charge, args.mult, coords)

    elif args.type == "reorg":
        ion_chg = args.charge + (1 if args.carrier == "hole" else -1)
        ion_mult = args.mult + 1 if args.mult % 2 == 1 else max(1, args.mult - 1)
        tag = "cat" if args.carrier == "hole" else "ani"
        write_gjf(outdir / f"{stem}_1_neu_at_neu.gjf", args.nproc, args.mem, f"{stem}_1_neu_at_neu.chk", base_method, "E0(Q0) neutral SP at neutral geom", args.charge, args.mult, coords)
        write_gjf(outdir / f"{stem}_2_{tag}_at_neu.gjf", args.nproc, args.mem, f"{stem}_2_{tag}_at_neu.chk", base_method, f"Eion(Q0) {args.carrier} vertical SP at neutral geom", ion_chg, ion_mult, coords)
        write_gjf(outdir / f"{stem}_3_{tag}_opt.gjf", args.nproc, args.mem, f"{stem}_3_{tag}_opt.chk", f"opt {base_method}", f"Eion(Qion) {args.carrier} Opt", ion_chg, ion_mult, coords)
        p4 = outdir / f"{stem}_4_neu_at_{tag}.gjf"
        p4.write_text(
            f"%nprocshared={args.nproc}\n%mem={args.mem}\n%oldchk={stem}_3_{tag}_opt.chk\n%chk={stem}_4_neu_at_{tag}.chk\n"
            f"#p {base_method} geom=check\n\nE0(Qion) neutral SP at optimized {args.carrier} geom\n\n{args.charge} {args.mult}\n\n",
            encoding="utf-8",
            newline="\n",
        )
        print(f"[生成] {p4}  (提示：须等 Step 3 优化完成后再提交 Step 4)")

    elif args.type == "coupling":
        if args.split <= 0 or args.split >= len(coords):
            raise SystemExit(f"[错误] coupling 模式必须指定合理的 --split N（1 <= N < {len(coords)}）")
        coords_a = coords[: args.split]
        coords_b = coords[args.split :]
        write_gjf(outdir / f"{stem}_monA.gjf", args.nproc, args.mem, f"{stem}_monA.chk", f"{base_method} nosymm pop=full", f"{stem} Monomer A", args.charge, args.mult, coords_a)
        write_gjf(outdir / f"{stem}_monB.gjf", args.nproc, args.mem, f"{stem}_monB.chk", f"{base_method} nosymm pop=full", f"{stem} Monomer B", args.charge, args.mult, coords_b)
        write_gjf(outdir / f"{stem}_dimerAB.gjf", args.nproc, args.mem, f"{stem}_dimerAB.chk", f"{base_method} nosymm pop=full iop(3/33=1)", f"{stem} Dimer AB (S-matrix)", args.charge, args.mult, coords)


if __name__ == "__main__":
    main()
