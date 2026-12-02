#!/bin/bash
# ==============================================================================
# 通用跨集群 Multiwfn 批处理与队列提交套件（零硬编码）
# 兼容调度器: SGE (qsub) / Slurm (sbatch) / PBS (qsub) / local (仅计算节点或本机)
# 环境变量覆盖:
#   MULTIWFN_BIN  : Multiwfn_noGUI 或 Multiwfn 可执行文件绝对路径
#   Multiwfnpath  : Multiwfn 所在目录（含 settings.ini）
#   HPC_SCHEDULER : auto | sge | slurm | pbs | local（默认 auto）
#   HPC_QUEUE     : 可选队列/分区名（如 all.q / compute）
#   HPC_SGE_PE    : SGE 并行环境名（默认 smp）
#
# 支持任务 (--task):
#   esp | rdg | orbital | adch | hirshfeld | mulliken | mayer | mpp | hole_elec | tdm | nto
# ==============================================================================

set -euo pipefail

TASK=""
WFN=""
TDLOG=""
STATE="1"
NPROCS="8"
GRID="2"
ORBITALS="h,l"
ATOMS="a"
SCHEDULER="${HPC_SCHEDULER:-auto}"
QUEUE="${HPC_QUEUE:-}"
SGE_PE="${HPC_SGE_PE:-smp}"
MWFN_BIN="${MULTIWFN_BIN:-}"
DRY_RUN="0"
ALLOW_LOGIN_NODE="${HPC_ALLOW_LOCAL:-0}"

usage() {
  cat <<'USAGE'
用法:
  mwfn_suite.sh --task <任务> --wfn <波函数文件> [选项]

必填参数:
  --task <name>          esp | rdg | orbital | adch | hirshfeld | mulliken | mayer | mpp | hole_elec | tdm | nto
  --wfn  <file>          波函数文件（.fchk / .fch / .wfn / .molden）

可选参数:
  --nproc <N>            核数（默认 8）
  --grid  <1|2|3>        网格质量（1=低, 2=中[默认], 3=高，适用于 orbital/rdg/hole_elec）
  --orbitals <list>      orbital 轨道列表（默认 h,l，如 h-1,h,l,l+1）
  --atoms <sel>          mpp 原子选择（默认 a=全部, h=重原子, 或 1-20）
  --tdlog <file>         激发态任务（hole_elec/tdm/nto）对应的 Gaussian TD-DFT .log 文件
  --state <N>            激发态序号（默认 1，即 S1）
  --scheduler <type>     auto[默认] | sge | slurm | pbs | local
  --queue <name>         队列/分区名（可选，留空走集群默认队列）
  --pe <name>            SGE 并行环境名（默认 smp）
  --mwfn-bin <path>      显式指定 Multiwfn_noGUI/Multiwfn 路径
  --allow-login-node     允许在 local 模式强制本机执行（仅确认是个人工作站时使用）
  --dry-run              仅生成目录、指令文件与作业脚本，不提交/不执行
  -h, --help             显示帮助
USAGE
  exit 1
}

while [ $# -gt 0 ]; do
  case "$1" in
    --task)             TASK="${2:-}"; shift 2 ;;
    --wfn)              WFN="${2:-}"; shift 2 ;;
    --tdlog)            TDLOG="${2:-}"; shift 2 ;;
    --state)            STATE="${2:-1}"; shift 2 ;;
    --nproc)            NPROCS="${2:-8}"; shift 2 ;;
    --grid)             GRID="${2:-2}"; shift 2 ;;
    --orbitals)         ORBITALS="${2:-h,l}"; shift 2 ;;
    --atoms)            ATOMS="${2:-a}"; shift 2 ;;
    --scheduler)        SCHEDULER="${2:-auto}"; shift 2 ;;
    --queue)            QUEUE="${2:-}"; shift 2 ;;
    --pe)               SGE_PE="${2:-smp}"; shift 2 ;;
    --mwfn-bin)         MWFN_BIN="${2:-}"; shift 2 ;;
    --allow-login-node) ALLOW_LOGIN_NODE="1"; shift 1 ;;
    --dry-run)          DRY_RUN="1"; shift 1 ;;
    -h|--help)          usage ;;
    *) echo "[错误] 未知参数: $1"; usage ;;
  esac
done

[ -z "$TASK" ] || [ -z "$WFN" ] && usage

if [ ! -f "$WFN" ]; then
  echo "[错误] 找不到波函数文件: $WFN" >&2
  exit 1
fi

if ! [[ "$NPROCS" =~ ^[0-9]+$ ]] || [ "$NPROCS" -lt 1 ]; then
  echo "[错误] --nproc 必须为正整数（当前: $NPROCS）" >&2
  exit 1
fi

if ! [[ "$STATE" =~ ^[0-9]+$ ]] || [ "$STATE" -lt 1 ]; then
  echo "[错误] --state 必须为正整数（当前: $STATE）" >&2
  exit 1
fi

if ! [[ "$GRID" =~ ^[123]$ ]]; then
  echo "[错误] --grid 仅支持 1 / 2 / 3（当前: $GRID）" >&2
  exit 1
fi

# 自动探测调度器
if [ "$SCHEDULER" = "auto" ]; then
  if command -v sbatch >/dev/null 2>&1; then
    SCHEDULER="slurm"
  elif command -v qsub >/dev/null 2>&1 && command -v qhost >/dev/null 2>&1; then
    SCHEDULER="sge"
  elif command -v qsub >/dev/null 2>&1; then
    SCHEDULER="pbs"
  else
    SCHEDULER="local"
  fi
fi

# 自动探测 Multiwfn 可执行文件与目录
detect_mwfn() {
  if [ -n "$MWFN_BIN" ] && [ -x "$MWFN_BIN" ]; then
    echo "$MWFN_BIN"
    return 0
  fi
  if [ -n "${Multiwfnpath:-}" ]; then
    for cand in "$Multiwfnpath/Multiwfn_noGUI" "$Multiwfnpath/Multiwfn"; do
      [ -x "$cand" ] && { echo "$cand"; return 0; }
    done
  fi
  for cmd in Multiwfn_noGUI Multiwfn; do
    p="$(command -v "$cmd" 2>/dev/null || true)"
    [ -n "$p" ] && { echo "$p"; return 0; }
  done
  shopt -s nullglob
  for cand in /opt/soft/Multi*noGUI*/Multiwfn_noGUI /opt/soft/Multiwfn*/Multiwfn_noGUI /opt/Multiwfn*/Multiwfn_noGUI /usr/local/Multiwfn*/Multiwfn_noGUI "$HOME"/Multiwfn*/Multiwfn_noGUI; do
    if [ -x "$cand" ]; then
      shopt -u nullglob
      echo "$cand"
      return 0
    fi
  done
  shopt -u nullglob
  return 1
}

is_login_node() {
  local host_name
  host_name="${HPC_HOSTNAME_OVERRIDE:-$(hostname 2>/dev/null || true)}"
  host_name="$(printf '%s' "$host_name" | tr '[:upper:]' '[:lower:]')"
  if [[ "$host_name" =~ ^(login|head|master|mgmt|console|portal|ln|mu|node00)([0-9._-].*)?$ ]]; then
    return 0
  fi
  if [ -z "${SLURM_JOB_ID:-}${JOB_ID:-}${PBS_JOBID:-}" ]; then
    if command -v sbatch >/dev/null 2>&1 || command -v qsub >/dev/null 2>&1 || [ -f /etc/slurm/slurm.conf ] || [ -n "${SGE_ROOT:-}" ]; then
      return 0
    fi
  fi
  return 1
}

RESOLVED_MWFN="$(detect_mwfn || true)"
if [ -z "$RESOLVED_MWFN" ]; then
  if [ "$DRY_RUN" = "1" ]; then
    RESOLVED_MWFN="Multiwfn_noGUI"
    MWFN_DIR="${Multiwfnpath:-}"
    echo "[提示] 未在本机 PATH 探测到 Multiwfn_noGUI；Dry-Run 脚本中暂以 Multiwfn_noGUI 占位（提交前请设置 MULTIWFN_BIN 或 Multiwfnpath）。"
  else
    echo "[错误] 未找到 Multiwfn_noGUI 或 Multiwfn，请通过 --mwfn-bin 或环境变量 Multiwfnpath / MULTIWFN_BIN 指定路径。" >&2
    exit 1
  fi
else
  MWFN_DIR="$(dirname "$(readlink -f "$RESOLVED_MWFN" 2>/dev/null || echo "$RESOLVED_MWFN")")"
fi

WFN_ABS="$(readlink -f "$WFN" 2>/dev/null || (cd "$(dirname "$WFN")" && printf '%s/%s' "$PWD" "$(basename "$WFN")"))"
WFN_BASE="$(basename "$WFN")"
PREFIX="${WFN_BASE%.*}"
OUTDIR="mwfn_${PREFIX}_${TASK}"
mkdir -p "$OUTDIR"

TDLOG_ABS=""
if [[ "$TASK" == "hole_elec" || "$TASK" == "tdm" || "$TASK" == "nto" ]]; then
  if [ -z "$TDLOG" ] || [ ! -f "$TDLOG" ]; then
    echo "[错误] 任务 $TASK 必须提供有效的 --tdlog <TD-DFT.log>" >&2
    exit 1
  fi
  TDLOG_ABS="$(readlink -f "$TDLOG" 2>/dev/null || (cd "$(dirname "$TDLOG")" && printf '%s/%s' "$PWD" "$(basename "$TDLOG")"))"
fi

# 作业名仅含安全字符且不以数字开头（兼容 SGE/PBS/Slurm）
RAW_NAME="$(printf '%s' "${PREFIX}_${TASK}" | tr -c 'A-Za-z0-9._-' '_')"
if [[ "$RAW_NAME" =~ ^[0-9] ]]; then
  JOBNAME="m${RAW_NAME}"
else
  JOBNAME="${RAW_NAME}"
fi
JOBNAME="${JOBNAME:0:32}"

CMD_FILE="${OUTDIR}/cmd_${TASK}.txt"
OUT_LOG="mwfn_${TASK}.out"

# 根据调度器确定线程变量与脚本扩展名
case "$SCHEDULER" in
  sge)   SCRIPT_EXT="sge";   CORES_EXPR="\${NSLOTS:-${NPROCS}}" ;;
  slurm) SCRIPT_EXT="slurm"; CORES_EXPR="\${SLURM_CPUS_PER_TASK:-${NPROCS}}" ;;
  pbs)   SCRIPT_EXT="pbs";   CORES_EXPR="\${PBS_NP:-${NPROCS}}" ;;
  local) SCRIPT_EXT="sh";    CORES_EXPR="${NPROCS}" ;;
  *) echo "[错误] 不支持的调度器: $SCHEDULER（可选 auto|sge|slurm|pbs|local）" >&2; exit 1 ;;
esac

JOB_FILE="${OUTDIR}/run_${TASK}.${SCRIPT_EXT}"

# 生成 Multiwfn 命令文件与核心执行段
RUN_BODY=""
case "$TASK" in
  esp)
    cat > "$CMD_FILE" <<'CMDEOF'
12
0
1
2
5
mol.pdb
-2
13
-1
q
CMDEOF
    RUN_BODY="tr -d '\r' < \"cmd_${TASK}.txt\" | \"\$MWFN_EXE\" \"\$WFN_FILE\" -nt \"\$NCORES\" > \"${OUT_LOG}\" 2>&1"
    ;;
  rdg)
    cat > "$CMD_FILE" <<CMDEOF
20
1
${GRID}
3
2
0
q
CMDEOF
    RUN_BODY="tr -d '\r' < \"cmd_${TASK}.txt\" | \"\$MWFN_EXE\" \"\$WFN_FILE\" -nt \"\$NCORES\" > \"${OUT_LOG}\" 2>&1"
    ;;
  adch)
    cat > "$CMD_FILE" <<'CMDEOF'
7
11
1
n
0
q
CMDEOF
    RUN_BODY="tr -d '\r' < \"cmd_${TASK}.txt\" | \"\$MWFN_EXE\" \"\$WFN_FILE\" -nt \"\$NCORES\" > \"${OUT_LOG}\" 2>&1"
    ;;
  hirshfeld)
    cat > "$CMD_FILE" <<'CMDEOF'
7
1
1
n
0
q
CMDEOF
    RUN_BODY="tr -d '\r' < \"cmd_${TASK}.txt\" | \"\$MWFN_EXE\" \"\$WFN_FILE\" -nt \"\$NCORES\" > \"${OUT_LOG}\" 2>&1"
    ;;
  mulliken)
    cat > "$CMD_FILE" <<'CMDEOF'
7
5
1
n
0
q
CMDEOF
    RUN_BODY="tr -d '\r' < \"cmd_${TASK}.txt\" | \"\$MWFN_EXE\" \"\$WFN_FILE\" -nt \"\$NCORES\" > \"${OUT_LOG}\" 2>&1"
    ;;
  mayer)
    cat > "$CMD_FILE" <<'CMDEOF'
9
1
n
0
q
CMDEOF
    RUN_BODY="tr -d '\r' < \"cmd_${TASK}.txt\" | \"\$MWFN_EXE\" \"\$WFN_FILE\" -nt \"\$NCORES\" > \"${OUT_LOG}\" 2>&1"
    ;;
  mpp)
    cat > "$CMD_FILE" <<CMDEOF
26
3
${ATOMS}
n
0
q
CMDEOF
    RUN_BODY="tr -d '\r' < \"cmd_${TASK}.txt\" | \"\$MWFN_EXE\" \"\$WFN_FILE\" -nt \"\$NCORES\" > \"${OUT_LOG}\" 2>&1"
    ;;
  orbital)
    echo "# orbital 列表: ${ORBITALS} (网格: ${GRID})" > "$CMD_FILE"
    RUN_BODY=$(cat <<ORBEOF
IFS=',' read -ra ORB_ARR <<< "${ORBITALS}"
for orb in "\${ORB_ARR[@]}"; do
  orb_clean="\$(echo "\$orb" | tr -d ' ')"
  tag="\$orb_clean"
  [ "\$orb_clean" = "h" ] && tag="HOMO"
  [ "\$orb_clean" = "l" ] && tag="LUMO"
  printf "5\n4\n%s\n%s\n2\n0\nq\n" "\$orb_clean" "${GRID}" > "cmd_orb_\${tag}.txt"
  "\$MWFN_EXE" "\$WFN_FILE" -nt "\$NCORES" < "cmd_orb_\${tag}.txt" > "mwfn_orb_\${tag}.out" 2>&1 || true
  if [ -f 1_MOvalue.cub ]; then
    mv -f 1_MOvalue.cub "\${tag}.cub"
    echo "[OK] 导出轨道格点: \${tag}.cub"
  else
    echo "[WARN] 未生成 1_MOvalue.cub（轨道: \$orb_clean），请检查 mwfn_orb_\${tag}.out"
  fi
done
ORBEOF
)
    ;;
  hole_elec)
    cat > "$CMD_FILE" <<CMDEOF
18
1
${TDLOG_ABS}
${STATE}
1
${GRID}
10
1
11
1
0
0
q
CMDEOF
    RUN_BODY="tr -d '\r' < \"cmd_${TASK}.txt\" | \"\$MWFN_EXE\" \"\$WFN_FILE\" -nt \"\$NCORES\" > \"${OUT_LOG}\" 2>&1"
    ;;
  tdm)
    cat > "$CMD_FILE" <<CMDEOF
18
5
${TDLOG_ABS}
2
0
q
CMDEOF
    RUN_BODY="tr -d '\r' < \"cmd_${TASK}.txt\" | \"\$MWFN_EXE\" \"\$WFN_FILE\" -nt \"\$NCORES\" > \"${OUT_LOG}\" 2>&1"
    ;;
  nto)
    cat > "$CMD_FILE" <<CMDEOF
18
6
${TDLOG_ABS}
${STATE}
2
S${STATE}_NTO.fch
0
q
CMDEOF
    RUN_BODY="tr -d '\r' < \"cmd_${TASK}.txt\" | \"\$MWFN_EXE\" \"\$WFN_FILE\" -nt \"\$NCORES\" > \"${OUT_LOG}\" 2>&1"
    ;;
  *)
    echo "[错误] 不支持的任务类型: $TASK" >&2
    usage
    ;;
esac

# 生成对应调度器的作业头
HEADER="#!/bin/bash"
CD_LINE='cd "$(dirname "$0")"'

if [ "$SCHEDULER" = "sge" ]; then
  HEADER=$(cat <<EOF
#!/bin/bash
#\$ -cwd
#\$ -j y
#\$ -o sge_${TASK}.o\$JOB_ID
#\$ -S /bin/bash
#\$ -N ${JOBNAME}
#\$ -pe ${SGE_PE} ${NPROCS}
EOF
)
  [ -n "$QUEUE" ] && HEADER="${HEADER}"$'\n'"#\$ -q ${QUEUE}"
  CD_LINE='cd "${SGE_O_WORKDIR:-$PWD}"'
elif [ "$SCHEDULER" = "slurm" ]; then
  HEADER=$(cat <<EOF
#!/bin/bash
#SBATCH --job-name=${JOBNAME}
#SBATCH --output=slurm_${TASK}.%j.out
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=${NPROCS}
EOF
)
  [ -n "$QUEUE" ] && HEADER="${HEADER}"$'\n'"#SBATCH --partition=${QUEUE}"
  CD_LINE='cd "${SLURM_SUBMIT_DIR:-$PWD}"'
elif [ "$SCHEDULER" = "pbs" ]; then
  HEADER=$(cat <<EOF
#!/bin/bash
#PBS -N ${JOBNAME}
#PBS -j oe
#PBS -o pbs_${TASK}.out
#PBS -l nodes=1:ppn=${NPROCS}
EOF
)
  [ -n "$QUEUE" ] && HEADER="${HEADER}"$'\n'"#PBS -q ${QUEUE}"
  CD_LINE='cd "${PBS_O_WORKDIR:-$PWD}"'
fi

MWFN_ENV_BLOCK=""
if [ -n "$MWFN_DIR" ]; then
  MWFN_ENV_BLOCK=$(cat <<ENVEOF
export Multiwfnpath="${MWFN_DIR}"
export PATH="${MWFN_DIR}:\$PATH"
ENVEOF
)
fi

cat > "$JOB_FILE" <<JOB_EOF
${HEADER}

set -e
${CD_LINE}

MWFN_EXE="${RESOLVED_MWFN}"
WFN_FILE="${WFN_ABS}"
${MWFN_ENV_BLOCK}
NCORES=${CORES_EXPR}
export KMP_STACKSIZE=200M
export OMP_NUM_THREADS="\$NCORES"
ulimit -s unlimited 2>/dev/null || true

echo "=== Multiwfn [${TASK}] Start: \$(date) on \$(hostname) (scheduler=${SCHEDULER}, cores=\$NCORES) ==="
${RUN_BODY} || true
echo "=== Multiwfn [${TASK}] End: \$(date) ==="
JOB_EOF

chmod +x "$JOB_FILE" 2>/dev/null || true

if [ "$DRY_RUN" = "1" ]; then
  echo "[Dry-Run] 调度器: ${SCHEDULER} | 任务目录: ${OUTDIR}"
  echo "  指令文件: ${CMD_FILE}"
  echo "  作业脚本: ${JOB_FILE}"
  exit 0
fi

case "$SCHEDULER" in
  sge|pbs)
    echo "正在提交 [${TASK}] 到 ${SCHEDULER} 队列（核数: ${NPROCS}，目录: ${OUTDIR}）"
    (cd "$OUTDIR" && qsub "$(basename "$JOB_FILE")")
    ;;
  slurm)
    echo "正在提交 [${TASK}] 到 Slurm 队列（核数: ${NPROCS}，目录: ${OUTDIR}）"
    (cd "$OUTDIR" && sbatch "$(basename "$JOB_FILE")")
    ;;
  local)
    if [ "$ALLOW_LOGIN_NODE" != "1" ] && is_login_node; then
      echo "[SAFETY BLOCK] 检测到当前可能处于集群登录节点（hostname=${HPC_HOSTNAME_OVERRIDE:-$(hostname 2>/dev/null || echo unknown)}），严禁直接在登录节点运行 Multiwfn！" >&2
      echo "               请改用 --scheduler sge|slurm|pbs 或先 --dry-run；若确认为个人工作站，请传入 --allow-login-node 或设置 HPC_ALLOW_LOCAL=1。" >&2
      exit 1
    fi
    echo "[提示] 使用 local 模式直接运行（已通过登录节点安全检查）。"
    (cd "$OUTDIR" && bash "$(basename "$JOB_FILE")")
    ;;
esac
