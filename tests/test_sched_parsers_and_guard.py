from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

sys.path.insert(0, str(SCRIPTS_DIR))
import hpc_sched_guard as sg


def _find_bash() -> str | None:
    if os.name == "nt":
        git_exe = shutil.which("git")
        if git_exe:
            cand = Path(git_exe).resolve().parents[1] / "bin" / "bash.exe"
            if cand.is_file():
                return str(cand)
        for env_key in ("ProgramFiles", "ProgramFiles(x86)"):
            base = os.environ.get(env_key, "")
            if base:
                cand = Path(base) / "Git" / "bin" / "bash.exe"
                if cand.is_file():
                    return str(cand)
    found = shutil.which("bash")
    if found and os.name == "nt" and "system32" in found.lower():
        return None
    return found


def _bash_available() -> bool:
    bash = _find_bash()
    if not bash:
        return False
    try:
        p = subprocess.run(
            [bash, "-c", "echo ok"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
        return p.returncode == 0 and "ok" in p.stdout
    except OSError:
        return False


def test_parse_sge_qstat_and_qhost():
    jobs = sg.parse_sge_qstat((FIXTURES_DIR / "sge_qstat.txt").read_text(encoding="utf-8"))
    assert len(jobs) == 3
    assert jobs[0]["job_id"] == "10421"
    assert jobs[0]["state"] == "r"
    assert jobs[0]["slots"] == 16
    assert jobs[0]["queue"] == "all.q@compute-0-1.local"
    assert jobs[1]["state"] == "qw"
    assert jobs[1]["slots"] == 8
    assert jobs[2]["state"] == "Eqw"

    hosts = sg.parse_sge_qhost((FIXTURES_DIR / "sge_qhost.txt").read_text(encoding="utf-8"))
    assert len(hosts) == 2
    assert hosts[0]["hostname"] == "compute-0-1.local"
    assert hosts[0]["ncpu"] == 32
    assert hosts[0]["load"] == pytest.approx(16.04)


def test_parse_slurm_squeue_sinfo_scontrol():
    jobs = sg.parse_slurm_squeue((FIXTURES_DIR / "slurm_squeue.txt").read_text(encoding="utf-8"))
    assert len(jobs) == 3
    assert jobs[0]["job_id"] == "482101"
    assert jobs[0]["state"] == "R"
    assert jobs[0]["nodelist"] == "node03"
    assert jobs[1]["state"] == "PD"
    assert jobs[2]["state"] == "CG"

    parts = sg.parse_slurm_sinfo((FIXTURES_DIR / "slurm_sinfo.txt").read_text(encoding="utf-8"))
    assert len(parts) == 3
    assert parts[0]["partition"] == "compute"
    assert parts[0]["is_default"] is True
    assert parts[1]["state"] == "idle"

    nodes = sg.parse_slurm_scontrol_node((FIXTURES_DIR / "slurm_scontrol_node.txt").read_text(encoding="utf-8"))
    assert len(nodes) == 2
    assert nodes[0]["node"] == "node01"
    assert nodes[0]["cpu_free"] == 48
    assert nodes[0]["mem_free_mb"] == 256000 - 65536
    assert nodes[1]["cpu_free"] == 0


def test_parse_pbs_qstat_and_pbsnodes():
    jobs = sg.parse_pbs_qstat((FIXTURES_DIR / "pbs_qstat.txt").read_text(encoding="utf-8"))
    assert len(jobs) == 2
    assert jobs[0]["job_id"] == "90123.pbshead"
    assert jobs[0]["state"] == "R"
    assert jobs[1]["state"] == "Q"

    nodes = sg.parse_pbsnodes((FIXTURES_DIR / "pbs_pbsnodes.txt").read_text(encoding="utf-8"))
    assert len(nodes) == 2
    assert nodes[0]["node"] == "compute01"
    assert nodes[0]["np"] == 32
    assert len(nodes[0]["jobs"]) == 2
    assert nodes[1]["state"] == "free"


def test_login_node_guard_matrix():
    for bad_host in ("login01", "head-node", "mu02.cluster", "ln01", "mgmt01"):
        res = sg.check_login_node_guard(hostname=bad_host, env={}, scheduler_cmds_present=False)
        assert res["blocked"] is True, bad_host

    # Scheduler binaries present without active job allocation -> blocked
    res_sched = sg.check_login_node_guard(hostname="workstation-a", env={}, scheduler_cmds_present=True)
    assert res_sched["blocked"] is True

    # Inside active Slurm/SGE/PBS job -> allowed
    res_job = sg.check_login_node_guard(hostname="login01", env={"SLURM_JOB_ID": "12345"}, scheduler_cmds_present=True)
    assert res_job["blocked"] is False

    # Explicit override -> allowed
    res_override = sg.check_login_node_guard(hostname="login01", env={}, scheduler_cmds_present=True, allow_local=True)
    assert res_override["blocked"] is False


@pytest.mark.skipif(not _bash_available(), reason="bash subprocess unavailable in current sandbox")
def test_mwfn_suite_dry_run_and_space_paths_and_guard(work_dir: Path):
    bash_bin = _find_bash()
    assert bash_bin is not None
    wfn = work_dir / "my mol.fchk"
    wfn.write_text("dummy fchk", encoding="utf-8")

    # Dry-run Slurm with space in filename
    p = subprocess.run(
        [
            bash_bin,
            (SCRIPTS_DIR / "mwfn_suite.sh").as_posix(),
            "--task",
            "esp",
            "--wfn",
            wfn.as_posix(),
            "--scheduler",
            "slurm",
            "--nproc",
            "4",
            "--dry-run",
        ],
        cwd=str(work_dir),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert p.returncode == 0, p.stderr + p.stdout
    outdir = work_dir / "mwfn_my mol_esp"
    job_file = outdir / "run_esp.slurm"
    assert job_file.exists()
    job_txt = job_file.read_text(encoding="utf-8")
    assert 'WFN_FILE="' in job_txt
    assert '"$WFN_FILE"' in job_txt
    assert "--cpus-per-task=4" in job_txt

    # Local login-node guard must block without --allow-login-node
    fake_bin = work_dir / "bin"
    fake_bin.mkdir()
    mwfn_fake = fake_bin / "Multiwfn_noGUI"
    mwfn_fake.write_text("#!/bin/sh\necho fake\n", encoding="utf-8")
    mwfn_fake.chmod(0o755)
    env = os.environ.copy()
    env["HPC_HOSTNAME_OVERRIDE"] = "login01"
    env.pop("SLURM_JOB_ID", None)
    env.pop("JOB_ID", None)
    env.pop("PBS_JOBID", None)

    p_blk = subprocess.run(
        [
            bash_bin,
            (SCRIPTS_DIR / "mwfn_suite.sh").as_posix(),
            "--task",
            "esp",
            "--wfn",
            wfn.as_posix(),
            "--scheduler",
            "local",
            "--mwfn-bin",
            mwfn_fake.as_posix(),
        ],
        cwd=str(work_dir),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert p_blk.returncode != 0
    assert "SAFETY BLOCK" in p_blk.stderr
