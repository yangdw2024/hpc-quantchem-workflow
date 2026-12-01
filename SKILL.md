---
name: hpc-quantchem-workflow
description: 通用跨平台 SSH 高性能计算（HPC）集群接入与量化/有机光电计算全流程工作流技能（零硬编码，适用于任意 Windows/macOS/Linux 电脑与任意 SGE/Slurm/PBS 集群）。覆盖：SSH 公钥免密配置与远程环境探测、安全作业调度与登录节点保护、Gaussian 16（Opt+Freq / TD-DFT+IOp(9/40=4) / S1优化 / 4点法内重组能 / 二聚体电子耦合三单点）输入生成与日志解析、半经典 Marcus 电荷转移/复合速率计算，以及 Multiwfn_noGUI 队列化批处理（ESP表面/RDG/HOMO-LUMO/ADCH/Hirshfeld/Mulliken/Mayer/MPP平面性/电子-空穴/NTO/跃迁偶极矩）。当用户需要让 Agent 连接任意 SSH 集群、部署跨环境量化表征与有机光电计算脚本、或执行上述计算与后处理时使用。
---

# 通用 HPC 集群 SSH 接入与量化/有机光电计算工作流

本技能为**完全可移植的通用套件**（不含任何硬编码 IP、账号或特定集群路径），可直接复制到任意电脑与任意 Linux HPC 集群使用。所有本地与远端脚本均打包在本技能的 `scripts/` 目录下，纯 Bash + Python 3 标准库实现，零第三方依赖。

---

## 1. 铁律与安全红线（所有环境强制遵守）

1. **严禁在登录节点直接跑重计算**：登录节点仅用于文件管理、编辑/生成输入、查看队列与有界读日志。严禁在登录节点直接运行 `g16`/`orca`/`vasp`/`gmx` 或未限核的 `Multiwfn_noGUI`（很多集群的 `settings.ini` 默认 `nthreads=32`，极易打满登录节点导致死机）。
2. **所有高危/写操作必须先征得用户确认**：在执行删除（`rm`）、覆盖已有输入/结果文件、取消/挂起作业（`qdel`/`scancel`/`qhold`）、提交作业或批量提交前，必须先列出完整路径、作业 ID 或准确命令，经用户明确同意后再执行。
3. **只操作用户指定的工作目录**：绝不修改系统目录或他人账户文件。
4. **先探环境，再干活**：首次接入未知集群时，先用纯只读命令探测调度器类型（SGE / Slurm / PBS）、账号配额、计算软件路径与封装命令，绝不凭猜测提交。
5. **大日志只做有界读取**：检查 `.log` / `.out` 时使用 `tail`、`head`、`grep`，禁止整文件 `cat` 刷屏。

---

## 2. 快速接入任意新集群（3 步走）

### 第 1 步：配置 SSH 免密连接
若本机尚未与目标服务器打通 SSH 免密，按 `references/ssh-onboarding.md` 执行：
1. 在本机生成独立密钥（`ssh-keygen -t ed25519`），并写入 `~/.ssh/config` 别名（例如 `<cluster-alias>`）；
2. 将本机 `.pub` 公钥内容以 `>>` **追加**（绝不覆盖）到远端 `~/.ssh/authorized_keys`（由用户在已有终端粘贴一行命令完成）；
3. 用纯只读非交互命令验证连通性（务必带 `-o BatchMode=yes` 防止卡死在密码提示，并用 `bash -lc` 加载远端登录环境）：
   ```bash
   ssh -o BatchMode=yes -o ConnectTimeout=10 <cluster-alias> 'bash -lc "whoami && hostname && pwd"'
   ```

### 第 2 步：只读探测集群环境
执行只读探测以识别调度器、节点资源、软件路径与已有提交封装脚本（详细对照表见 `references/scheduler-cheatsheet.md`）：
- **调度器**：检测 `sbatch`/`squeue`（Slurm）、`qsub`+`qhost`（SGE）、`qsub`+`pbsnodes`（PBS/Torque）。
- **核数配额与队列**：SGE 查 `qconf -srqs` / `qhost`；Slurm 查 `sinfo` / `sacctmgr`。
- **软件路径**：查 `which g16 formchk Multiwfn_noGUI Multiwfn python3` 及 `/opt`、`/opt/soft`、`module avail`。
- **检查 Multiwfn 线程陷阱**：读取 `settings.ini` 中的 `nthreads=`，确保所有批处理均显式传入 `-nt <核数>` 覆盖默认值。

### 第 3 步（可选）：一键部署脚本到远端集群
如需直接在远端集群命令行使用整套脚本及 17 个独立快捷命令，使用本技能自带的部署脚本（先确认远端目标目录不会覆盖用户已有文件）：
```bash
bash scripts/deploy_to_hpc.sh <cluster-alias> <remote_script_dir>
```
部署完成后会在 `<remote_script_dir>` 下生成：
- `workflows/`：核心通用脚本（`mwfn_suite.sh`、`parse_fch_props.py`、`gen_g16_workflow.py`、`calc_ct_marcus.py`）
- `standalone/`：17 个极简参数独立脚本（`run_esp.sh`、`run_rdg.sh`、`run_homo_lumo.sh`、`run_adch.sh`、`run_hirshfeld.sh`、`run_mayer.sh`、`run_mpp.sh`、`get_fch_props.sh`、`gen_tddft.sh`、`parse_tddft.sh`、`run_hole_elec.sh`、`run_nto.sh`、`run_tdm.sh`、`gen_reorg.sh`、`calc_reorg.sh`、`gen_coupling.sh`、`calc_marcus.sh`）

---

## 3. 核心工作流与脚本用法（本地与远端完全一致）

以下脚本均位于本技能 `scripts/` 目录（部署到集群后位于 `<remote_script_dir>/workflows/`）：

### 3.1 纯 Python 秒读 `.fchk`/`.fch` 分子基础性质（`scripts/parse_fch_props.py`）
不依赖 Multiwfn，适合在登录节点或本机秒速批量汇总分子式、SCF 能量、**HOMO/LUMO/能隙 (eV)**、**偶极矩 (Debye)**、三维分子尺寸与外接范德华包围盒体积 (Å³)：
```bash
python3 scripts/parse_fch_props.py mol.fchk
python3 scripts/parse_fch_props.py ./fchk_dir --recurse --csv summary.csv
```

### 3.2 Multiwfn 队列化表征套件（`scripts/mwfn_suite.sh`）
自动识别 SGE / Slurm / PBS 调度器（也可通过 `--scheduler sge|slurm|pbs|local` 指定），自动探测 `Multiwfn_noGUI`/`Multiwfn`（也可通过环境变量 `MULTIWFN_BIN` / `Multiwfnpath` 或 `--mwfn-bin` 指定），强制传入 `-nt` 覆盖 `settings.ini` 线程数、设置 `ulimit -s unlimited` 与 `KMP_STACKSIZE=200M`，自动兼容 Windows CRLF 指令文件，并支持 `--dry-run` 仅生成脚本不提交：

- **常规分子性质（基态 `.fchk`/`.wfn`/`.molden`）**：
  - `--task esp`：分子表面定量分析（vdW 体积、表面积、正负面积、$\nu$、$\Pi$、MPI、极值点 + `surf.cub`/`mapfunc.cub`）
  - `--task rdg`：RDG / NCI 弱相互作用（`func1.cub` + `func2.cub` + `output.txt`，支持 `--grid 1|2|3`）
  - `--task orbital`：前线/指定轨道格点（默认 `--orbitals h,l`，支持 `h-1,h,l,l+1`）
  - `--task adch` / `hirshfeld` / `mulliken`：原子电荷（`adch`/`hirshfeld` 内置选原子密度 `1`，防 NaN）
  - `--task mayer`：Mayer 键级与原子价态
  - `--task mpp`：分子平面性 MPP / SDP（支持 `--atoms a|h|范围`）
- **激发态分析（需同时提供 TD-DFT `.fchk` 与 `--tdlog <td.log>`）**：
  - `--task hole_elec`：电子-空穴分析（Multiwfn `18->1`，`--state N`）
  - `--task nto`：自然跃迁轨道 NTO 导出 `.fch`（Multiwfn `18->6`，`--state N`）
  - `--task tdm`：跃迁偶极矩矩阵（Multiwfn `18->5`）

```bash
# 示例（建议先加 --dry-run 检查生成的 .sge/.slurm 脚本）
bash scripts/mwfn_suite.sh --task esp --wfn mol.fchk --nproc 8 --dry-run
bash scripts/mwfn_suite.sh --task hole_elec --wfn td.fchk --tdlog td.log --state 1 --nproc 8
```

### 3.3 Sobereva 规范 Gaussian 16 输入生成（`scripts/gen_g16_workflow.py`）
从 `.xyz` 一键生成规范 `.gjf`（生成后请人工核对方法、电荷/多重度与资源，再按集群封装命令提交）：
- `--type optfreq`：基态几何优化 + 频率（默认 `b3lyp/6-31G(d) em=gd3bj`）
- `--type tddft`：激发态单点（自动加 `td=(direct,nstates=N) iop(9/40=4)`，确保 Multiwfn 电子-空穴/NTO/TDM 精度）
- `--type s1opt`：$S_1$ 激发态几何优化（`td=(direct,nstates=6,root=1) opt`）
- `--type reorg`：**四点法内重组能** 4 个完整 `.gjf`（支持 `--carrier hole|electron`；Step 4 自动采用 `%oldchk` + `geom=check`）
- `--type coupling`：**二聚体电子耦合 $V$ 投影法** 3 个单点 `.gjf`（按 `--split N` 切分单体 A/B，自动加 `nosymm pop=full` 与二聚体 `iop(3/33=1)`）

```bash
python3 scripts/gen_g16_workflow.py --type tddft --xyz mol.xyz --func cam-b3lyp --basis "def2SVP" --solvent chloroform
python3 scripts/gen_g16_workflow.py --type reorg --xyz mol.xyz --carrier hole --func b3lyp --basis "6-311G(d,p)"
python3 scripts/gen_g16_workflow.py --type coupling --xyz dimer.xyz --split 42 --func b3lyp --basis "6-31G(d)"
```

### 3.4 激发态、Opt/Freq 诊断、四点重组能、二聚体耦合与 Marcus 速率后处理（`scripts/calc_ct_marcus.py`）
```bash
# 解析 Opt/Freq 收敛、虚频与 Link 报错诊断（l9999/l502/l301/l103/l913）
python3 scripts/calc_ct_marcus.py optfreq mol_optfreq.log

# 解析 TD-DFT 激发能、波长、振子强度 f、跃迁电偶极矩 (Debye) 与主要轨道跃迁
python3 scripts/calc_ct_marcus.py tddft mol_tddft.log

# 从 4 个 .log 自动计算内重组能 λ1、λ2、λ_in (eV / meV)
python3 scripts/calc_ct_marcus.py reorg --e0-q0 1.log --eion-q0 2.log --eion-qion 3.log --e0-qion 4.log

# 校验二聚体耦合 .log (nosymm/pop=full/iop(3/33=1)) 并给出 ESID 耦合估算
python3 scripts/calc_ct_marcus.py coupling dimerAB.log

# 半经典 Marcus 公式计算电荷转移速率 k_CT / 电荷复合速率 k_CR 与寿命 τ
python3 scripts/calc_ct_marcus.py marcus --V 15.2 --lam-in 0.25 --lam-out 0.30 --dG -0.45 --T 298.15

# 解析 Multiwfn_noGUI 输出（ESP / ADCH / MPP / Hole-Electron）
python3 scripts/calc_ct_marcus.py multiwfn mwfn_esp.out
```

### 3.5 调度器队列解析与登录节点安全守卫（`scripts/hpc_sched_guard.py`）
- 统一解析 SGE（`qstat`/`qhost`）、Slurm（`squeue`/`sinfo`/`scontrol show node`）与 PBS（`qstat`/`pbsnodes`）输出，并在 `mwfn_suite.sh --scheduler local` 时自动阻断在 `login*`/`head*`/`mu*` 等登录节点误跑重计算（仅个人工作站可显式传 `--allow-login-node`）。

---

## 4. 配套参考文档与协同边界

- `references/ssh-onboarding.md`：跨系统（Windows/macOS/Linux）SSH 密钥生成、`~/.ssh/config` 写法、安全追加 `authorized_keys`、撤销权限与故障排查。
- `references/scheduler-cheatsheet.md`：SGE / Slurm / PBS 常用命令对照表、登录节点保护清单、Multiwfn `settings.ini` 与 `formchk` 避坑指南。
- `docs/REPLAY_CASE_STUDY.md`：脱敏全链路运行回放案例。
- **与 `hpc-web-copilot` 的边界**：本技能负责 **SSH 直连多调度器集群**及**全套 Gaussian / Multiwfn / Marcus 解析与计算内核**；若目标集群屏蔽 22 端口仅开放网页终端（KKVIEW / AC Console / Open OnDemand），请协同使用 `hpc-web-copilot`（其通过 `qc_workflow_bridge.py` 复用本技能解析逻辑，不重复维护）。
