# HPC QuantChem Workflow (`@yangdw2024/hpc-quantchem-workflow`)

Zero-hardcoding DeepSeek Harness skill bundle and CLI workflow toolkit for SSH HPC clusters (SGE, Slurm, PBS), Gaussian 16 quantum chemistry calculations, Multiwfn_noGUI queued batch post-processing, and semi-classical Marcus charge-transfer kinetics.

## What this bundle provides

- Registers the `hpc-quantchem-workflow` skill directly into DSH (`ctx.skills`) with its full bundled `scripts/` and `references/` directory.
- Pure Bash + Python 3 standard-library scripts with zero third-party dependencies:
  - `scripts/parse_fch_props.py`: parse `.fch`/`.fchk` formula, SCF energy, HOMO/LUMO gap, dipole moment, and 3D bounding box.
  - `scripts/mwfn_suite.sh`: SGE/Slurm/PBS/local queued batch Multiwfn_noGUI runner covering 11 ground-state and excited-state analyses (`esp`, `rdg`, `orbital`, `adch`, `hirshfeld`, `mulliken`, `mayer`, `mpp`, `hole_elec`, `nto`, `tdm`) with built-in login-node guard.
  - `scripts/gen_g16_workflow.py`: Gaussian 16 input generator (`optfreq`, `tddft`, `s1opt`, 4-point reorganization energy `reorg`, dimer coupling `coupling`).
  - `scripts/calc_ct_marcus.py`: Opt/Freq diagnosis, TD-DFT parsing, 4-point reorganization energy, dimer coupling validation, Marcus charge-transfer/recombination rates, and Multiwfn output parsing.
  - `scripts/hpc_sched_guard.py`: SGE / Slurm / PBS queue & node output parsers plus login-node safety guard.
  - `scripts/deploy_to_hpc.sh`: one-command deployment of helper scripts to remote HPC clusters.
- Companion Web-portal skill: [hpc-web-copilot](https://github.com/yangdw2024/hpc-web-copilot) (for firewalled Web HPC portals without direct SSH; delegates QC/Marcus parsing back to this repository).
- See [REPLAY_CASE_STUDY.md](REPLAY_CASE_STUDY.md) for a full sanitized end-to-end replay.

## Usage

After installing the plugin in DSH, start a new session and invoke `/hpc-quantchem-workflow` or ask the agent to connect to your SSH cluster or generate Gaussian/Multiwfn workflows.

For Claude Code, Codex, Cursor, or Antigravity, run:

```bash
npx -y @yangdw2024/hpc-quantchem-workflow
```
