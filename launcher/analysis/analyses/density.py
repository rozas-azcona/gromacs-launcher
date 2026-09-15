"""Density calculation and optional frame extraction from production EDR files."""

import os
import subprocess


DETAIL_HEADERS = [
    "System",
    "Replica",
    "Source EDR",
    "Average Density (kg/m^3)",
    "Frames",
    "Extracted Structures",
    "Status",
    "Error",
]


def _read_density(edr_path):
    try:
        import panedr
    except ModuleNotFoundError as exc:
        raise RuntimeError("Density analysis requires the 'panedr' package") from exc

    try:
        frame_data = panedr.edr_to_df(edr_path)
    except Exception as exc:  # panedr exposes backend-specific exceptions
        raise RuntimeError(f"Could not read density data from '{edr_path}': {exc}") from exc
    if "Density" not in frame_data.columns:
        raise ValueError(f"EDR file '{edr_path}' does not contain a Density observable")
    if "Time" in frame_data.columns:
        times = frame_data["Time"]
    else:
        times = frame_data.index
    density = frame_data["Density"]
    rows = [
        (float(time), float(value))
        for time, value in zip(times, density)
        if value == value  # NaN-safe without requiring pandas in this module
    ]
    if not rows:
        raise ValueError(f"EDR file '{edr_path}' contains no valid density values")
    return rows


def _crop_time(rows, time_crop):
    if time_crop in (None, ""):
        return rows
    try:
        start, end = (float(value) for value in str(time_crop).split(":", 1))
    except (TypeError, ValueError) as exc:
        raise ValueError("density.time_crop must use the format 'start:end'") from exc
    if end > 0:
        rows = [(time, density) for time, density in rows if start <= time <= end]
    else:
        rows = [(time, density) for time, density in rows if time >= start]
    if not rows:
        raise ValueError("density.time_crop removed all density frames")
    return rows


def _extract_frame(trajectory, topology, output, time, executable, group):
    os.makedirs(os.path.dirname(output), exist_ok=True)
    command = [
        executable,
        "trjconv",
        "-f",
        trajectory,
        "-s",
        topology,
        "-o",
        output,
        "-dump",
        str(time),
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


def run_density_analysis(case, settings, output_dir, executable="gmx_mpi"):
    """Calculate mean production density and optionally extract representative GRO frames."""
    edr_setting = str(settings.get("edr", "4_prod/nvt_run.edr"))
    trajectory_setting = str(settings.get("trajectory", "4_prod/nvt_run.xtc"))
    topology_setting = str(settings.get("topology", "4_prod/nvt_run.tpr"))
    executable = str(settings.get("gmx_executable_path", executable))
    group = str(settings.get("group", "System"))
    average_fraction = float(settings.get("average_fraction", 0.2))
    if not 0 < average_fraction <= 1:
        raise ValueError("density.average_fraction must be in the interval (0, 1]")
    num_extract = int(settings.get("num_extract", settings.get("num_replicas", 1)))
    if num_extract < 0:
        raise ValueError("density.num_extract must be >= 0")
    extract = bool(settings.get("extract", False))
    output_case_dir = os.path.join(output_dir, case.system)
    rows = []
    output_paths = []

    for replica in range(1, case.configured_replicas + 1):
        replica_path = os.path.join(case.case_path, f"rep_{replica}")
        edr_path = edr_setting if os.path.isabs(edr_setting) else os.path.join(replica_path, edr_setting)
        relative_edr = os.path.relpath(edr_path, case.case_path)
        extracted = []
        try:
            density_rows = _crop_time(_read_density(edr_path), settings.get("time_crop", ""))
            tail_length = max(1, int(len(density_rows) * average_fraction))
            average_density = sum(value for _, value in density_rows[-tail_length:]) / tail_length

            if extract and num_extract:
                trajectory = (
                    trajectory_setting
                    if os.path.isabs(trajectory_setting)
                    else os.path.join(replica_path, trajectory_setting)
                )
                topology = (
                    topology_setting
                    if os.path.isabs(topology_setting)
                    else os.path.join(replica_path, topology_setting)
                )
                if not os.path.isfile(trajectory):
                    raise FileNotFoundError(f"Trajectory not found: {trajectory}")
                if not os.path.isfile(topology):
                    raise FileNotFoundError(f"Topology not found: {topology}")
                selected = sorted(
                    density_rows,
                    key=lambda item: abs(item[1] - average_density),
                )[:num_extract]
                for index, (time, _) in enumerate(selected, start=1):
                    output = os.path.join(output_case_dir, f"density_{replica}_{index}.gro")
                    _extract_frame(trajectory, topology, output, time, executable, group)
                    extracted.append(os.path.relpath(output, output_dir))
                    output_paths.append(output)

            rows.append(
                {
                    "System": case.system,
                    "Replica": replica,
                    "Source EDR": relative_edr,
                    "Average Density (kg/m^3)": average_density,
                    "Frames": len(density_rows),
                    "Extracted Structures": ";".join(extracted),
                    "Status": "OK",
                    "Error": "",
                }
            )
        except (FileNotFoundError, OSError, RuntimeError, ValueError) as exc:
            rows.append(
                {
                    "System": case.system,
                    "Replica": replica,
                    "Source EDR": relative_edr,
                    "Average Density (kg/m^3)": None,
                    "Frames": 0,
                    "Extracted Structures": ";".join(extracted),
                    "Status": "Error",
                    "Error": str(exc),
                }
            )
    return DETAIL_HEADERS, rows, output_paths
