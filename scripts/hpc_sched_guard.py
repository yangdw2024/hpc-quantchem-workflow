#!/usr/bin/env python3
"""
Cross-scheduler queue/node output parsers and login-node safety guard (zero deps).

Supports:
  - SGE: qstat, qhost
  - Slurm: squeue, sinfo, scontrol show node
  - PBS / Torque: qstat, pbsnodes
  - Login-node anti-misrun guard for heavy compute commands (g16, orca, vasp, gmx, Multiwfn)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

LOGIN_HOST_RE = re.compile(
    r"^(?:login|head|master|mgmt|console|portal|ln|mu|node00)(?:[0-9._-].*)?$",
    re.IGNORECASE,
)


def check_login_node_guard(
    hostname: str | None = None,
    env: Mapping[str, str] | None = None,
    scheduler_cmds_present: bool = False,
    allow_local: bool = False,
) -> dict[str, Any]:
    """Return whether direct compute execution must be blocked on this host."""
    env_map = os.environ if env is None else env
    raw_host = hostname or env_map.get("HPC_HOSTNAME_OVERRIDE") or socket.gethostname()
    host = raw_host.strip().lower()

    if allow_local or env_map.get("HPC_ALLOW_LOCAL", "0") == "1":
        return {"blocked": False, "hostname": host, "reason": "explicitly allowed"}

    in_job = bool(
        env_map.get("SLURM_JOB_ID")
        or env_map.get("JOB_ID")
        or env_map.get("PBS_JOBID")
    )
    if in_job:
        return {"blocked": False, "hostname": host, "reason": "inside active scheduler allocation"}

    if LOGIN_HOST_RE.match(host):
        return {
            "blocked": True,
            "hostname": host,
            "reason": f"hostname '{host}' matches cluster login/head node pattern",
        }

    if scheduler_cmds_present or env_map.get("SGE_ROOT"):
        return {
            "blocked": True,
            "hostname": host,
            "reason": "scheduler environment detected without an active job allocation",
        }

    return {"blocked": False, "hostname": host, "reason": "non-login workstation"}


def parse_sge_qstat(text: str) -> list[dict[str, Any]]:
    """Parse standard `qstat` / `qstat -u` table output."""
    jobs: list[dict[str, Any]] = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("job-ID") or set(s) <= {"-"}:
            continue
        parts = s.split()
        if len(parts) < 8 or not parts[0].isdigit():
            continue
        # Format: job-ID prior name user state submit/start date time [queue] slots [ja-task-ID]
        job_id = parts[0]
        prior = float(parts[1])
        name = parts[2]
        user = parts[3]
        state = parts[4]
        submit_date = parts[5]
        submit_time = parts[6]
        # Remaining tokens: either [queue, slots, ...] or [slots, ...]
        rest = parts[7:]
        queue = ""
        slots = 1
        if len(rest) >= 2 and "@" in rest[0]:
            queue = rest[0]
            slots = int(rest[1]) if rest[1].isdigit() else 1
        elif rest and rest[0].isdigit():
            slots = int(rest[0])
        jobs.append(
            {
                "scheduler": "sge",
                "job_id": job_id,
                "priority": prior,
                "name": name,
                "user": user,
                "state": state,
                "submit_at": f"{submit_date} {submit_time}",
                "queue": queue,
                "slots": slots,
            }
        )
    return jobs


def parse_sge_qhost(text: str) -> list[dict[str, Any]]:
    """Parse `qhost` output."""
    hosts: list[dict[str, Any]] = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("HOSTNAME") or set(s) <= {"-"}:
            continue
        parts = s.split()
        if len(parts) < 8:
            continue
        hostname = parts[0]
        if hostname == "global":
            continue
        ncpu = int(parts[2]) if parts[2].isdigit() else None
        nsoc = int(parts[3]) if parts[3].isdigit() else None
        ncor = int(parts[4]) if parts[4].isdigit() else None
        load = None if parts[6] == "-" else float(parts[6])
        hosts.append(
            {
                "hostname": hostname,
                "arch": parts[1],
                "ncpu": ncpu,
                "nsoc": nsoc,
                "ncor": ncor,
                "load": load,
                "memtot": parts[7],
                "memuse": parts[8] if len(parts) > 8 else "-",
            }
        )
    return hosts


def parse_slurm_squeue(text: str) -> list[dict[str, Any]]:
    """Parse standard `squeue` / `squeue -u` output (with or without header)."""
    jobs: list[dict[str, Any]] = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith(("JOBID", "CLUSTER:")):
            continue
        parts = s.split()
        if len(parts) < 7 or not re.match(r"^\d+(?:_\d+)?$", parts[0]):
            continue
        # JOBID PARTITION NAME USER ST TIME NODES NODELIST(REASON)
        if len(parts) >= 8:
            jobs.append(
                {
                    "scheduler": "slurm",
                    "job_id": parts[0],
                    "partition": parts[1],
                    "name": parts[2],
                    "user": parts[3],
                    "state": parts[4],
                    "time": parts[5],
                    "nodes": int(parts[6]) if parts[6].isdigit() else 1,
                    "nodelist": " ".join(parts[7:]),
                }
            )
        else:
            # Compact format: JOBID NAME ST CPUS MEM TIME NODELIST
            jobs.append(
                {
                    "scheduler": "slurm",
                    "job_id": parts[0],
                    "name": parts[1],
                    "state": parts[2],
                    "cpus": parts[3],
                    "mem": parts[4],
                    "time": parts[5],
                    "nodelist": parts[6],
                }
            )
    return jobs


def parse_slurm_sinfo(text: str) -> list[dict[str, Any]]:
    """Parse `sinfo` partition table output."""
    parts_list: list[dict[str, Any]] = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("PARTITION"):
            continue
        cols = s.split()
        if len(cols) < 6:
            continue
        part_name = cols[0].rstrip("*")
        is_default = cols[0].endswith("*")
        parts_list.append(
            {
                "partition": part_name,
                "is_default": is_default,
                "avail": cols[1],
                "timelimit": cols[2],
                "nodes": int(cols[3]) if cols[3].isdigit() else 0,
                "state": cols[4],
                "nodelist": cols[-1],
            }
        )
    return parts_list


def parse_slurm_scontrol_node(text: str) -> list[dict[str, Any]]:
    """Parse `scontrol show node` output (single or multiple node blocks)."""
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text.strip()) if b.strip()]
    results: list[dict[str, Any]] = []
    for blk in blocks:
        m_name = re.search(r"\bNodeName=(\S+)", blk)
        if not m_name:
            continue

        def _int(key: str, block: str = blk) -> int:
            m = re.search(rf"\b{key}=(\d+)", block)
            return int(m.group(1)) if m else 0

        def _str(key: str, default: str = "UNKNOWN", block: str = blk) -> str:
            m = re.search(rf"\b{key}=(\S+)", block)
            return m.group(1) if m else default

        cpu_tot = _int("CPUTot")
        cpu_alloc = _int("CPUAlloc")
        mem_tot = _int("RealMemory")
        mem_alloc = _int("AllocMem")
        load_str = _str("CPULoad", "N/A")
        try:
            cpu_load: float | None = float(load_str)
        except ValueError:
            cpu_load = None

        results.append(
            {
                "node": m_name.group(1),
                "state": _str("State"),
                "cpu_tot": cpu_tot,
                "cpu_alloc": cpu_alloc,
                "cpu_free": max(0, cpu_tot - cpu_alloc),
                "cpu_load": cpu_load,
                "mem_tot_mb": mem_tot,
                "mem_alloc_mb": mem_alloc,
                "mem_free_mb": max(0, mem_tot - mem_alloc),
            }
        )
    return results


def parse_pbs_qstat(text: str) -> list[dict[str, Any]]:
    """Parse standard PBS/Torque `qstat` tabular output."""
    jobs: list[dict[str, Any]] = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith(("Job id", "Job ID")) or set(s) <= {"-"}:
            continue
        parts = s.split()
        if len(parts) < 6 or not re.match(r"^\d+", parts[0]):
            continue
        jobs.append(
            {
                "scheduler": "pbs",
                "job_id": parts[0],
                "name": parts[1],
                "user": parts[2],
                "time_use": parts[3],
                "state": parts[4],
                "queue": parts[5],
            }
        )
    return jobs


def parse_pbsnodes(text: str) -> list[dict[str, Any]]:
    """Parse `pbsnodes -a` output."""
    nodes: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for raw in text.splitlines():
        if not raw.strip():
            if cur:
                nodes.append(cur)
                cur = None
            continue
        if not raw[0].isspace():
            if cur:
                nodes.append(cur)
            cur = {"node": raw.strip(), "state": "unknown", "np": 0, "jobs": []}
            continue
        if cur is None:
            continue
        stripped = raw.strip()
        if "=" in stripped:
            k, v = [x.strip() for x in stripped.split("=", 1)]
            if k == "state":
                cur["state"] = v
            elif k == "np" and v.isdigit():
                cur["np"] = int(v)
            elif k == "jobs":
                cur["jobs"] = [j.strip() for j in v.split(",") if j.strip()]
    if cur:
        nodes.append(cur)
    return nodes


def main() -> int:
    ap = argparse.ArgumentParser(description="HPC scheduler output parser & login-node guard")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_guard = sub.add_parser("guard", help="Check login-node execution guard")
    p_guard.add_argument("--hostname", default=None)
    p_guard.add_argument("--scheduler-present", action="store_true")
    p_guard.add_argument("--allow-local", action="store_true")

    p_parse = sub.add_parser("parse", help="Parse scheduler command output file")
    p_parse.add_argument(
        "--kind",
        required=True,
        choices=["sge-qstat", "sge-qhost", "slurm-squeue", "slurm-sinfo", "slurm-node", "pbs-qstat", "pbs-nodes"],
    )
    p_parse.add_argument("file", help="Path to captured command output")

    args = ap.parse_args()
    if args.cmd == "guard":
        res = check_login_node_guard(
            hostname=args.hostname,
            scheduler_cmds_present=args.scheduler_present,
            allow_local=args.allow_local,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 1 if res["blocked"] else 0

    text = Path(args.file).read_text(encoding="utf-8", errors="replace")
    dispatch = {
        "sge-qstat": parse_sge_qstat,
        "sge-qhost": parse_sge_qhost,
        "slurm-squeue": parse_slurm_squeue,
        "slurm-sinfo": parse_slurm_sinfo,
        "slurm-node": parse_slurm_scontrol_node,
        "pbs-qstat": parse_pbs_qstat,
        "pbs-nodes": parse_pbsnodes,
    }
    print(json.dumps(dispatch[args.kind](text), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
