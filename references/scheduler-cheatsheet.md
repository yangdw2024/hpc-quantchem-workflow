# SGE / Slurm / PBS 调度器命令对照与安全避坑手册

## 1. 三大主流作业调度器命令对照

| 操作 | SGE (Grid Engine) | Slurm | PBS / Torque |
|---|---|---|---|
| 提交作业 | `qsub job.sge` | `sbatch job.slurm` | `qsub job.pbs` |
| 查看本人作业 | `qstat -u $USER`（或集群封装 `qa`） | `squeue -u $USER` | `qstat -u $USER` |
| 查看所有节点负载 | `qhost`（或 `pestat`） | `sinfo` / `scontrol show node` | `pbsnodes -a` |
| 删除/取消作业 | `qdel <JOBID>` | `scancel <JOBID>` | `qdel <JOBID>` |
| 挂起 / 释放作业 | `qhold <JOBID>` / `qrls <JOBID>` | `scontrol hold/release <JOBID>` | `qhold` / `qrls` |
| 查看账号核数配额 | `qconf -srqs` | `sacctmgr show assoc user=$USER` | `qmgr -c "p s"` |
| 作业内获取分配核数 | `$NSLOTS` | `$SLURM_CPUS_PER_TASK` | `$PBS_NP` |
| 作业内工作目录变量 | `$SGE_O_WORKDIR` | `$SLURM_SUBMIT_DIR` | `$PBS_O_WORKDIR` |

---

## 2. 集群通用安全避坑清单

1. **登录节点严禁重计算**：
   - 登录节点通常核数少、内存小且多人共用。
   - 严禁在登录节点直接跑 `g16`、`orca`、`vasp`、`gmx`、`Multiwfn_noGUI` 或大规模 `formchk` 批处理。
   - 如集群提供了封装提交命令（例如 `subg16`、`g16sub` 等集群封装命令），**优先遵守集群封装命令**提交量化计算。

2. **Multiwfn `settings.ini` 线程数陷阱**：
   - Linux 版 `Multiwfn_noGUI` 安装目录下的 `settings.ini` 常预设 `nthreads= 16` 或 `32`。
   - 无论在计算节点还是队列作业里，务必设置：
     ```bash
     export Multiwfnpath=<Multiwfn所在目录>
     export KMP_STACKSIZE=200M
     ulimit -s unlimited
     Multiwfn_noGUI input.fchk -nt <实际申请核数>
     ```
   - 命令行 `-nt` 会覆盖 `settings.ini` 中的默认线程数，防止超线程抢核或把登录节点卡死。

3. **Gaussian `.chk` → `.fchk` 转换（`formchk`）**：
   - `formchk` 往往不在默认 `PATH` 中，需先 `source $g16root/g16/bsd/g16.profile` 或用绝对路径调用。
   - 批量转换大 `.chk` 文件时，建议走计算队列或确认计算节点负载宽松后在计算节点执行。

4. **Windows 与 Linux 换行符兼容**：
   - Windows 编辑的 `.gjf`、`.sh`、Multiwfn 指令 `.txt` 可能带 `\r\n`（CRLF）。
   - 脚本与指令文件在 Linux 上使用前建议经 `tr -d '\r'` 或 `dos2unix` 处理。

5. **Multiwfn 3.8 常见退出码判读**：
   - `exit 0`：正常结束。
   - `exit 59`（`list-directed I/O`）：stdin 尾部多余输入导致的无害退出；只要 `.out` 日志关键指标与目标 `.cub`/`.fch` 产物完整即视为成功。
   - `exit 24`（`EOF during read`）：指令链不完整、stdin 提前结束，需检查菜单交互顺序。
