# End-to-End Sanitized Replay Case Study (`hpc-quantchem-workflow`)

> **Disclaimer**: All hostnames (`login01`, `compute-0-1`), usernames (`researcher01`), job IDs, and molecular metrics below are sanitized replay examples matching the offline fixtures in `tests/fixtures/`.

---

## Stage 1 · Non-Interactive SSH Probe & Login-Node Protection

```text
$ ssh -o BatchMode=yes -o ConnectTimeout=10 my-hpc 'bash -lc "whoami && hostname && which sbatch qsub Multiwfn_noGUI"'
researcher01
login01
/opt/sge/bin/lx-amd64/qsub
/opt/soft/Multiwfn_3.8_noGUI/Multiwfn_noGUI
```

If an operator accidentally attempts a local Multiwfn run on `login01`, the built-in login-node guard blocks it immediately:

```text
$ bash scripts/mwfn_suite.sh --task esp --wfn donor_a.fchk --scheduler local
[SAFETY BLOCK] 检测到当前可能处于集群登录节点（hostname=login01），严禁直接在登录节点运行 Multiwfn！
               请改用 --scheduler sge|slurm|pbs 或先 --dry-run；若确认为个人工作站，请传入 --allow-login-node 或设置 HPC_ALLOW_LOCAL=1。
```

---

## Stage 2 · Generate TD-DFT & 4-Point Reorganization Energy Inputs

```text
$ python3 scripts/gen_g16_workflow.py --type tddft --xyz donor_a.xyz --func cam-b3lyp --basis "def2SVP" --solvent chloroform
[生成] donor_a_tddft.gjf

$ python3 scripts/gen_g16_workflow.py --type reorg --xyz donor_a.xyz --carrier hole --func b3lyp --basis "6-311G(d,p)"
[生成] donor_a_1_neu_at_neu.gjf
[生成] donor_a_2_cat_at_neu.gjf
[生成] donor_a_3_cat_opt.gjf
[生成] donor_a_4_neu_at_cat.gjf  (提示：须等 Step 3 优化完成后再提交 Step 4)
```

---

## Stage 3 · Queue Monitoring, Failure Diagnosis & Retry

Monitoring the SGE queue and checking bounded log tails:

```text
$ qstat -u researcher01
job-ID  prior   name         user         state submit/start at     queue                      slots
-----------------------------------------------------------------------------------------------------
 10421 0.55500 donor_a_opt   researcher01 r     11/10/2026 09:15:22 all.q@compute-0-1.local       16
 10422 0.50000 donor_a_td    researcher01 qw    11/10/2026 09:16:05                                8
```

Suppose Step 3 (`donor_a_3_cat_opt.log`) stops with `l9999`:

```text
$ python3 scripts/calc_ct_marcus.py optfreq donor_a_3_cat_opt.log
{
  "normal_termination": false,
  "error_termination": true,
  "error_link": "l9999",
  "error_diagnosis": "Optimization failed to converge within MaxCycle; check geometry, restart from last step, or try opt=calcfc.",
  "optimization_converged": false
}
```

**Recovery**: Restart from the checkpoint using `opt=(calcfc,maxcycle=128) geom=check guess=read` and resubmit. After completion, verify zero imaginary frequencies (`n_imaginary == 0`):

```text
$ python3 scripts/calc_ct_marcus.py optfreq donor_a_3_cat_opt_retry.log
{
  "normal_termination": true,
  "error_termination": false,
  "optimization_converged": true,
  "scf_hartree": -499.75500000,
  "n_imaginary": 0,
  "is_minimum": true
}
```

---

## Stage 4 · Queued Multiwfn Batching (`--dry-run` -> `qsub`)

Always preview the generated scheduler script with `--dry-run` before submitting:

```text
$ bash scripts/mwfn_suite.sh --task esp --wfn donor_a_tddft.fchk --nproc 8 --dry-run
[Dry-Run] 调度器: sge | 任务目录: mwfn_donor_a_tddft_esp
  指令文件: mwfn_donor_a_tddft_esp/cmd_esp.txt
  作业脚本: mwfn_donor_a_tddft_esp/run_esp.sge

$ bash scripts/mwfn_suite.sh --task esp --wfn donor_a_tddft.fchk --nproc 8
正在提交 [esp] 到 sge 队列（核数: 8，目录: mwfn_donor_a_tddft_esp）
Your job 10435 ("donor_a_tddft_esp") has been submitted
```

Parse Multiwfn quantitative outputs:

```text
$ python3 scripts/calc_ct_marcus.py multiwfn mwfn_donor_a_tddft_esp/mwfn_esp.out
{
  "task": "esp",
  "volume_a3": 177.82135,
  "surface_area_a2": 210.021,
  "min_esp_kcal": -28.45,
  "max_esp_kcal": 35.12,
  "mpi_kcal": 10.4049,
  "nu": 0.2184
}
```

---

## Stage 5 · TD-DFT, 4-Point Reorganization Energy & Marcus Rate Summary

```text
$ python3 scripts/calc_ct_marcus.py tddft donor_a_tddft.log
State  Sym           E(eV)    λ(nm)        f   |μ|(D)  Main Transitions
----------------------------------------------------------------------------------
S1     Singlet-A    2.5000   495.94   0.7500    5.083  45->46 (92.5%); 44->47 (2.9%)
S2     Singlet-A    3.1000   399.95   0.0450    1.271  44->46 (84.5%)

$ python3 scripts/calc_ct_marcus.py reorg \
  --e0-q0 donor_a_1_neu_at_neu.log \
  --eion-q0 donor_a_2_cat_at_neu.log \
  --eion-qion donor_a_3_cat_opt_retry.log \
  --e0-qion donor_a_4_neu_at_cat.log
=== 四点法内重组能计算结果 ===
E0(Q0)      =    -500.00000000 Hartree  (donor_a_1_neu_at_neu.log)
Eion(Q0)    =    -499.75000000 Hartree  (donor_a_2_cat_at_neu.log)
Eion(Qion)  =    -499.75500000 Hartree  (donor_a_3_cat_opt_retry.log)
E0(Qion)    =    -499.99600000 Hartree  (donor_a_4_neu_at_cat.log)
-------------------------------------------------------
λ1 (离子态弛豫) = 0.005000 Ha = 0.1361 eV = 136.06 meV
λ2 (中性态弛豫) = 0.004000 Ha = 0.1088 eV = 108.85 meV
λ_in (总内重组能)= 0.009000 Ha = 0.2449 eV = 244.90 meV

$ python3 scripts/calc_ct_marcus.py marcus --V 15.2 --lam-in 0.2449 --lam-out 0.30 --dG -0.45 --T 298.15
=== 半经典 Marcus 电荷转移/复合速率计算 ===
电子耦合 |V|     = 15.2000 meV (0.015200 eV)
总重组能 λ       = 0.5449 eV  (λ_in=0.2449 + λ_out=0.3000 eV)
吉布斯自由能 ΔG  = -0.4500 eV
温度 T           = 298.15 K  (k_B T = 0.02569 eV)
-------------------------------------------------------
活化能垒 ΔG#     = 0.0041 eV
反应速率 k       = 9.0359e+12 s^-1
特征时间 τ = 1/k = 1.1067e-01 ps  (1.1067e-04 ns)
```
