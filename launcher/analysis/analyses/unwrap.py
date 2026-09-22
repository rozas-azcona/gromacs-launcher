"""Unwrap production XTC trajectories with GROMACS."""

import glob
import os
import subprocess


DETAIL_HEADERS = [
    "System",
    "Replica",
    "Source Trajectory",
    "Output Trajectory",
    "Status",
    "Error",
]


def _resolve_replica_path(replica_path, configured_path):
    if os.path.isabs(configured_path):
        return configured_path
    return os.path.join(replica_path, configured_path)


def _find_trajectory(replica_path, configured_trajectory):
    """Resolve one trajectory for a replica, preferring the configured file."""
    candidate = _resolve_replica_path(replica_path, configured_trajectory)
    if os.path.isfile(candidate):
        return candidate

    # A production directory can contain a differently named trajectory when
    # the MDP deffnm was customized. In that case, use the first XTC in 4_prod.
    if any(char in configured_trajectory for char in "*?["):
        matches = sorted(glob.glob(candidate))
    else:
        matches = sorted(glob.glob(os.path.join(replica_path, "4_prod", "*.xtc")))
    return matches[0] if matches else None


def unwrap_trajectory(
    trajectory_path,
    topology_path,
    output_path,
    executable="gmx_mpi",
    group="System",
    pbc="nojump",
):
    """Run ``gmx trjconv`` to remove periodic-boundary jumps from an XTC."""
    if not os.path.isfile(trajectory_path):
        raise FileNotFoundError(f"Trajectory not found: {trajectory_path}")
    if not os.path.isfile(topology_path):
        raise FileNotFoundError(f"Topology not found: {topology_path}")
    if not str(executable).strip():
        raise ValueError("The GROMACS executable must not be empty")
    if not str(group).strip():
        raise ValueError("The GROMACS selection group must not be empty")
    if not str(pbc).strip():
        raise ValueError("The pbc mode must not be empty")

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    command = [
        str(executable),
        "trjconv",
        "-f",
        trajectory_path,
        "-s",
        topology_path,
        "-o",
        output_path,
        "-pbc",
        str(pbc),
        "-overwrite",
    ]
    result = subprocess.run(
        command,
        input=f"{group}\n",
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip() or "gmx trjconv failed"
        raise RuntimeError(message)
    return output_path


def run_unwrap_analysis(case, settings, output_dir, executable="gmx_mpi"):
    """Unwrap one configured trajectory per replica.

    The output path is ``<output_dir>/<system>/unwrapped_<replica>.xtc``;
    replica directories are intentionally omitted from the output layout.
    The returned rows are suitable for the standard CSV reporting helper.
    """
    configured_trajectory = str(
        settings.get("trajectory", settings.get("xtc", "4_prod/nvt_run.xtc"))
    )
    configured_topology = str(settings.get("topology", settings.get("tpr", "4_prod/nvt_run.tpr")))
    executable = str(settings.get("gmx_executable_path", settings.get("gmx", executable)))
    group = str(settings.get("group", "System"))
    pbc = str(settings.get("pbc", "nojump"))

    system_output_dir = os.path.join(output_dir, case.system)
    rows = []
    output_paths = []
    for replica in range(1, case.configured_replicas + 1):
        replica_path = os.path.join(case.case_path, f"rep_{replica}")
        trajectory_path = _find_trajectory(replica_path, configured_trajectory)
        relative_source = (
            os.path.relpath(trajectory_path, case.case_path) if trajectory_path else ""
        )
        output_path = os.path.join(system_output_dir, f"unwrapped_{replica}.xtc")
        relative_output = os.path.relpath(output_path, output_dir)
        try:
            if trajectory_path is None:
                raise FileNotFoundError(
                    f"No XTC trajectory found for replica {replica} in "
                    f"{os.path.join(replica_path, '4_prod')}"
                )
            topology_path = _resolve_replica_path(replica_path, configured_topology)
            unwrap_trajectory(
                trajectory_path,
                topology_path,
                output_path,
                executable=executable,
                group=group,
                pbc=pbc,
            )
            status = "OK"
            error = ""
            output_paths.append(output_path)
        except (FileNotFoundError, OSError, RuntimeError, ValueError) as exc:
            status = "Error"
            error = str(exc)

        rows.append(
            {
                "System": case.system,
                "Replica": replica,
                "Source Trajectory": relative_source,
                "Output Trajectory": relative_output,
                "Status": status,
                "Error": error,
            }
        )
    return DETAIL_HEADERS, rows, output_paths
