#!/bin/bash
# ==============================================================================
# 一键部署本技能的通用量化/有机光电脚本到任意 SSH HPC 集群
# 用法:
#   bash deploy_to_hpc.sh <ssh_host_alias> <remote_base_dir>
# 示例:
#   bash deploy_to_hpc.sh my-hpc /home/alice/scripts/qc_kit
#
# 说明:
#   - 仅向 <remote_base_dir>/workflows 和 <remote_base_dir>/standalone 写入脚本
#   - 绝不自动修改远端 ~/.bashrc 或 ~/.bash_profile；部署完成后会打印可选 PATH 配置行
# ==============================================================================

set -euo pipefail

if [ $# -lt 2 ]; then
  echo "用法: $0 <ssh_host_alias> <remote_base_dir>"
  exit 1
fi

HOST="$1"
REMOTE_BASE="${2%/}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

if [ "$REMOTE_BASE" = "~" ] || [ "${REMOTE_BASE#~/}" != "$REMOTE_BASE" ]; then
  REMOTE_HOME="$(ssh -o BatchMode=yes -o ConnectTimeout=10 "$HOST" 'printf "%s" "$HOME"')"
  if [ "$REMOTE_BASE" = "~" ]; then
    REMOTE_BASE="$REMOTE_HOME"
  else
    REMOTE_BASE="${REMOTE_HOME}/${REMOTE_BASE#~/}"
  fi
fi

echo "[1/3] 在远端 ${HOST} 创建目录: ${REMOTE_BASE}/{workflows,standalone}"
ssh -o BatchMode=yes -o ConnectTimeout=10 "$HOST" "mkdir -p '${REMOTE_BASE}/workflows' '${REMOTE_BASE}/standalone'"

echo "[2/3] 上传核心脚本到 ${HOST}:${REMOTE_BASE}/workflows/"
scp -o BatchMode=yes \
  "${SCRIPT_DIR}/mwfn_suite.sh" \
  "${SCRIPT_DIR}/parse_fch_props.py" \
  "${SCRIPT_DIR}/gen_g16_workflow.py" \
  "${SCRIPT_DIR}/calc_ct_marcus.py" \
  "${HOST}:${REMOTE_BASE}/workflows/"

echo "[3/3] 在远端生成 17 个独立快捷脚本并校验语法"
# shellcheck disable=SC2029
ssh -o BatchMode=yes -o ConnectTimeout=10 "$HOST" "REMOTE_BASE='${REMOTE_BASE}' bash -s" <<'REMOTE_EOF'
set -e
WF="${REMOTE_BASE}/workflows"
DIR="${REMOTE_BASE}/standalone"

# 修正可能来自 Windows 的 CRLF
for f in "$WF"/mwfn_suite.sh "$WF"/*.py; do
  tr -d '\r' < "$f" > "${f}.tmp" && mv -f "${f}.tmp" "$f"
done
chmod +x "$WF"/mwfn_suite.sh "$WF"/*.py

cat > "$DIR/run_esp.sh" <<EOF
#!/bin/bash
set -euo pipefail
[ \$# -lt 1 ] && { echo "用法: \$0 <mol.fchk> [核数,默认8] [--dry-run]"; exit 1; }
WFN="\$1"; N="\${2:-8}"; DRY="\${3:-}"
[ "\$N" = "--dry-run" ] && { DRY="--dry-run"; N=8; }
ARGS=(--task esp --wfn "\$WFN" --nproc "\$N")
[ -n "\$DRY" ] && ARGS+=("\$DRY")
exec "${WF}/mwfn_suite.sh" "\${ARGS[@]}"
EOF

cat > "$DIR/run_rdg.sh" <<EOF
#!/bin/bash
set -euo pipefail
[ \$# -lt 1 ] && { echo "用法: \$0 <mol.fchk> [网格1|2|3,默认2] [核数,默认8] [--dry-run]"; exit 1; }
WFN="\$1"; GRID="\${2:-2}"; N="\${3:-8}"; DRY="\${4:-}"
[ "\$GRID" = "--dry-run" ] && { DRY="--dry-run"; GRID=2; N=8; }
[ "\$N" = "--dry-run" ] && { DRY="--dry-run"; N=8; }
ARGS=(--task rdg --wfn "\$WFN" --grid "\$GRID" --nproc "\$N")
[ -n "\$DRY" ] && ARGS+=("\$DRY")
exec "${WF}/mwfn_suite.sh" "\${ARGS[@]}"
EOF

cat > "$DIR/run_homo_lumo.sh" <<EOF
#!/bin/bash
set -euo pipefail
[ \$# -lt 1 ] && { echo "用法: \$0 <mol.fchk> [轨道列表,默认h,l] [网格,默认2] [核数,默认8] [--dry-run]"; exit 1; }
WFN="\$1"; ORBS="\${2:-h,l}"; GRID="\${3:-2}"; N="\${4:-8}"; DRY="\${5:-}"
[ "\$ORBS" = "--dry-run" ] && { DRY="--dry-run"; ORBS="h,l"; GRID=2; N=8; }
[ "\$GRID" = "--dry-run" ] && { DRY="--dry-run"; GRID=2; N=8; }
[ "\$N" = "--dry-run" ] && { DRY="--dry-run"; N=8; }
ARGS=(--task orbital --wfn "\$WFN" --orbitals "\$ORBS" --grid "\$GRID" --nproc "\$N")
[ -n "\$DRY" ] && ARGS+=("\$DRY")
exec "${WF}/mwfn_suite.sh" "\${ARGS[@]}"
EOF

for t in adch hirshfeld mayer; do
cat > "$DIR/run_${t}.sh" <<EOF
#!/bin/bash
set -euo pipefail
[ \$# -lt 1 ] && { echo "用法: \$0 <mol.fchk> [核数,默认8] [--dry-run]"; exit 1; }
WFN="\$1"; N="\${2:-8}"; DRY="\${3:-}"
[ "\$N" = "--dry-run" ] && { DRY="--dry-run"; N=8; }
ARGS=(--task ${t} --wfn "\$WFN" --nproc "\$N")
[ -n "\$DRY" ] && ARGS+=("\$DRY")
exec "${WF}/mwfn_suite.sh" "\${ARGS[@]}"
EOF
done

cat > "$DIR/run_mpp.sh" <<EOF
#!/bin/bash
set -euo pipefail
[ \$# -lt 1 ] && { echo "用法: \$0 <mol.fchk> [原子选择:a|h|范围,默认a] [核数,默认4] [--dry-run]"; exit 1; }
WFN="\$1"; ATOMS="\${2:-a}"; N="\${3:-4}"; DRY="\${4:-}"
[ "\$ATOMS" = "--dry-run" ] && { DRY="--dry-run"; ATOMS="a"; N=4; }
[ "\$N" = "--dry-run" ] && { DRY="--dry-run"; N=4; }
ARGS=(--task mpp --wfn "\$WFN" --atoms "\$ATOMS" --nproc "\$N")
[ -n "\$DRY" ] && ARGS+=("\$DRY")
exec "${WF}/mwfn_suite.sh" "\${ARGS[@]}"
EOF

cat > "$DIR/get_fch_props.sh" <<EOF
#!/bin/bash
set -euo pipefail
[ \$# -lt 1 ] && { echo "用法: \$0 <mol.fchk 或 目录> [导出csv文件名]"; exit 1; }
TARGET="\$1"; OUTCSV="\${2:-}"
if [ -n "\$OUTCSV" ]; then
  exec python3 "${WF}/parse_fch_props.py" "\$TARGET" --csv "\$OUTCSV"
else
  exec python3 "${WF}/parse_fch_props.py" "\$TARGET"
fi
EOF

cat > "$DIR/gen_tddft.sh" <<EOF
#!/bin/bash
set -euo pipefail
[ \$# -lt 1 ] && { echo "用法: \$0 <mol.xyz> [泛函,默认cam-b3lyp] [基组,默认def2SVP] [溶剂,可选]"; exit 1; }
XYZ="\$1"; FUNC="\${2:-cam-b3lyp}"; BASIS="\${3:-def2SVP}"; SOLV="\${4:-}"
ARGS=(--type tddft --xyz "\$XYZ" --func "\$FUNC" --basis "\$BASIS")
[ -n "\$SOLV" ] && ARGS+=(--solvent "\$SOLV")
exec python3 "${WF}/gen_g16_workflow.py" "\${ARGS[@]}"
EOF

cat > "$DIR/parse_tddft.sh" <<EOF
#!/bin/bash
set -euo pipefail
[ \$# -lt 1 ] && { echo "用法: \$0 <td.log> [最大激发态数,默认15]"; exit 1; }
exec python3 "${WF}/calc_ct_marcus.py" tddft "\$1" --max-states "\${2:-15}"
EOF

cat > "$DIR/run_hole_elec.sh" <<EOF
#!/bin/bash
set -euo pipefail
[ \$# -lt 2 ] && { echo "用法: \$0 <td.fchk> <td.log> [激发态号,默认1] [核数,默认8] [--dry-run]"; exit 1; }
WFN="\$1"; TDLOG="\$2"; ST="\${3:-1}"; N="\${4:-8}"; DRY="\${5:-}"
[ "\$ST" = "--dry-run" ] && { DRY="--dry-run"; ST=1; N=8; }
[ "\$N" = "--dry-run" ] && { DRY="--dry-run"; N=8; }
ARGS=(--task hole_elec --wfn "\$WFN" --tdlog "\$TDLOG" --state "\$ST" --nproc "\$N")
[ -n "\$DRY" ] && ARGS+=("\$DRY")
exec "${WF}/mwfn_suite.sh" "\${ARGS[@]}"
EOF

cat > "$DIR/run_nto.sh" <<EOF
#!/bin/bash
set -euo pipefail
[ \$# -lt 2 ] && { echo "用法: \$0 <td.fchk> <td.log> [激发态号,默认1] [核数,默认8] [--dry-run]"; exit 1; }
WFN="\$1"; TDLOG="\$2"; ST="\${3:-1}"; N="\${4:-8}"; DRY="\${5:-}"
[ "\$ST" = "--dry-run" ] && { DRY="--dry-run"; ST=1; N=8; }
[ "\$N" = "--dry-run" ] && { DRY="--dry-run"; N=8; }
ARGS=(--task nto --wfn "\$WFN" --tdlog "\$TDLOG" --state "\$ST" --nproc "\$N")
[ -n "\$DRY" ] && ARGS+=("\$DRY")
exec "${WF}/mwfn_suite.sh" "\${ARGS[@]}"
EOF

cat > "$DIR/run_tdm.sh" <<EOF
#!/bin/bash
set -euo pipefail
[ \$# -lt 2 ] && { echo "用法: \$0 <td.fchk> <td.log> [核数,默认8] [--dry-run]"; exit 1; }
WFN="\$1"; TDLOG="\$2"; N="\${3:-8}"; DRY="\${4:-}"
[ "\$N" = "--dry-run" ] && { DRY="--dry-run"; N=8; }
ARGS=(--task tdm --wfn "\$WFN" --tdlog "\$TDLOG" --nproc "\$N")
[ -n "\$DRY" ] && ARGS+=("\$DRY")
exec "${WF}/mwfn_suite.sh" "\${ARGS[@]}"
EOF

cat > "$DIR/gen_reorg.sh" <<EOF
#!/bin/bash
set -euo pipefail
[ \$# -lt 1 ] && { echo "用法: \$0 <mol.xyz> [hole|electron,默认hole] [泛函,默认b3lyp] [基组,默认6-311G(d,p)]"; exit 1; }
exec python3 "${WF}/gen_g16_workflow.py" --type reorg --xyz "\$1" --carrier "\${2:-hole}" --func "\${3:-b3lyp}" --basis "\${4:-6-311G(d,p)}"
EOF

cat > "$DIR/calc_reorg.sh" <<EOF
#!/bin/bash
set -euo pipefail
[ \$# -lt 4 ] && { echo "用法: \$0 <1_neu_at_neu.log> <2_ion_at_neu.log> <3_ion_opt.log> <4_neu_at_ion.log>"; exit 1; }
exec python3 "${WF}/calc_ct_marcus.py" reorg --e0-q0 "\$1" --eion-q0 "\$2" --eion-qion "\$3" --e0-qion "\$4"
EOF

cat > "$DIR/gen_coupling.sh" <<EOF
#!/bin/bash
set -euo pipefail
[ \$# -lt 2 ] && { echo "用法: \$0 <dimer.xyz> <单体A原子数> [泛函,默认b3lyp] [基组,默认6-31G(d)]"; exit 1; }
exec python3 "${WF}/gen_g16_workflow.py" --type coupling --xyz "\$1" --split "\$2" --func "\${3:-b3lyp}" --basis "\${4:-6-31G(d)}"
EOF

cat > "$DIR/calc_marcus.sh" <<EOF
#!/bin/bash
set -euo pipefail
[ \$# -lt 3 ] && { echo "用法: \$0 <V_meV> <lam_in_eV> <dG_eV> [lam_out_eV,默认0] [T_K,默认298.15]"; exit 1; }
exec python3 "${WF}/calc_ct_marcus.py" marcus --V "\$1" --lam-in "\$2" --dG "\$3" --lam-out "\${4:-0}" --T "\${5:-298.15}"
EOF

chmod +x "$DIR"/*.sh
bash -n "$WF/mwfn_suite.sh"
for s in "$DIR"/*.sh; do bash -n "$s"; done
python3 -m py_compile "$WF"/*.py
set -- "$DIR"/*.sh
echo "DEPLOY_VERIFIED_OK (standalone=$#)"
REMOTE_EOF

echo ""
echo "[完成] 如需在远端任意目录直接敲脚本名，可在远端 ~/.bashrc 与 ~/.bash_profile 末尾追加:"
echo "  export PATH=\"${REMOTE_BASE}/standalone:\$PATH\""
