# HPC QuantChem Workflow (`@yangdw2024/hpc-quantchem-workflow`)

Zero-hardcoding DeepSeek Harness skill bundle and CLI workflow toolkit for SSH HPC clusters (SGE, Slurm, PBS), Gaussian 16 quantum chemistry calculations, Multiwfn_noGUI queued batch post-processing, and semi-classical Marcus charge-transfer kinetics.

## What this bundle provides

- Registers the `hpc-quantchem-workflow` skill directly into DSH (`ctx.skills`) with its full bundled `scripts/` and `references/` directory.
- Pure Bash + Python 3 standard-library scripts with zero third-party dependencies:
  - `scripts/parse_fch_props.py`: parse `.fch`/`.fchk` formula, SCF energy, HOMO/LUMO gap, dipole moment, and 3D bounding box.
  - `scripts/mwfn_suite.sh`: SGE/Slurm/PBS/local queued batch Multiwfn_noGUI runner covering 11 ground-state and excited-state analyses (`esp`, `rdg`, `orbital`, `adch`, `hirshfeld`, `mulliken`, `mayer`, `mpp`, `hole_elec`, `nto`, `tdm`).
  - `scripts/gen_g16_workflow.py`: Gaussian 16 input generator (`optfreq`, `tddft`, `s1opt`, 4-point reorganization energy `reorg`, dimer coupling `coupling`).
  - `scripts/calc_ct_marcus.py`: TD-DFT parsing, 4-point reorganization energy, and Marcus charge-transfer/recombination rates.
  - `scripts/deploy_to_hpc.sh`: one-command deployment of helper scripts to remote HPC clusters.

## Usage

After installing the plugin in DSH, start a new session and invoke `/hpc-quantchem-workflow` or ask the agent to connect to your SSH cluster or generate Gaussian/Multiwfn workflows.

For Claude Code, Codex, Cursor, or Antigravity, run:

```bash
npx -y @yangdw2024/hpc-quantchem-workflow
```
