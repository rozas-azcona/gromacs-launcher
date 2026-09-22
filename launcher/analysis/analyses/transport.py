"""Launcher adapter for the optional electrolyte-transport package."""

from __future__ import annotations

import os
from typing import Any

from ._external import (
    clone_config,
    import_optional,
    load_scientific_template,
    resolve_path,
    set_nested,
    write_toml,
)

DETAIL_HEADERS = [
    "System",
    "Replica",
    "Topology",
    "Trajectory",
    "Trajectory Source",
    "Status",
    "Error",
]

SUMMARY_HEADERS = [
    "System",
    "Configured Replicas",
    "Processed Replicas",
    "Conductivity (S/m)",
    "Self Conductivity (S/m)",
    "Distinct Conductivity (S/m)",
    "Haven Ratio",
    "Output Directory",
    "Status",
    "Error",
]


def _trajectory_paths(case, settings: dict) -> tuple[str, list[str], str]:
    source = str(settings.get("trajectory_source", settings.get("trajectory_mode", "production"))).lower()
    if source not in {"production", "unwrapped"}:
        raise ValueError("analysis.transport.trajectory_source must be 'production' or 'unwrapped'")

    topology_setting = str(settings.get("topology", "4_prod/nvt_run.tpr"))
    topology_paths = [
        resolve_path(topology_setting, os.path.join(case.case_path, f"rep_{replica}"))
        for replica in range(1, case.configured_replicas + 1)
    ]

    if source == "production":
        trajectory_setting = str(
            settings.get("trajectory", settings.get("production_trajectory", "4_prod/nvt_run.xtc"))
        )
        trajectories = [
            resolve_path(trajectory_setting, os.path.join(case.case_path, f"rep_{replica}"))
            for replica in range(1, case.configured_replicas + 1)
        ]
    else:
        analysis_output_dir = str(settings.get("_analysis_output_dir", os.getcwd()))
        trajectory_setting = str(
            settings.get(
                "unwrapped_trajectory",
                "unwrapped/{system}/unwrapped_{replica}.xtc",
            )
        )
        trajectories = []
        for replica in range(1, case.configured_replicas + 1):
            rendered = trajectory_setting.format(
                system=case.system,
                case=case.system,
                replica=replica,
                replica_index=replica,
            )
            trajectories.append(resolve_path(rendered, analysis_output_dir))
    return source, topology_paths, trajectories


def _build_transport_config(case, settings: dict, output_dir: str) -> tuple[dict, list[str], list[str], str]:
    config_dir = str(settings.get("_analysis_config_dir", os.getcwd()))
    template = load_scientific_template(settings, config_dir, "transport")
    config = clone_config(template)
    source, topologies, trajectories = _trajectory_paths(case, settings)

    files = config.setdefault("files", {})
    if not isinstance(files, dict):
        raise ValueError("Scientific transport template section [files] must be a table")
    files.pop("topology", None)
    files.pop("trajectory", None)
    files.pop("replicas", None)
    config.pop("replicas", None)
    files["topologies"] = topologies
    files["trajectories"] = trajectories

    if "temperature_K" in settings:
        set_nested(config, "system", "temperature_K", float(settings["temperature_K"]))
    if settings.get("pbc_mode") not in (None, ""):
        set_nested(config, "pbc", "mode", str(settings["pbc_mode"]))
    if source == "unwrapped" and settings.get("pbc_mode", "") in (None, ""):
        # An already unwrapped trajectory should not be unwrapped a second time.
        set_nested(config, "pbc", "mode", "none")

    generated_path = os.path.join(output_dir, "transport_config.toml")
    return config, topologies, trajectories, write_toml(generated_path, config)


def run_transport_analysis(case, settings: dict):
    """Run transport once per system, averaging all configured replicas there."""
    output_root = str(settings.get("_analysis_output_dir", os.getcwd()))
    system_output_dir = os.path.join(output_root, "transport", case.system)
    os.makedirs(system_output_dir, exist_ok=True)

    source = str(settings.get("trajectory_source", settings.get("trajectory_mode", "production"))).lower()
    details = []
    summaries = []
    topologies = trajectories = []
    try:
        config, topologies, trajectories, config_path = _build_transport_config(
            case, settings, system_output_dir
        )
        missing = [path for path in [*topologies, *trajectories] if not os.path.isfile(path)]
        if missing:
            raise FileNotFoundError("Transport input not found: " + "; ".join(missing))

        run_conductivity_analysis = import_optional(
            "electrolyte_transport", "run_conductivity_analysis", "transport"
        )
        previous_dir = os.getcwd()
        try:
            os.chdir(system_output_dir)
            result: dict[str, Any] = run_conductivity_analysis(config_path)
        finally:
            os.chdir(previous_dir)

        for replica, (topology, trajectory) in enumerate(zip(topologies, trajectories), start=1):
            details.append({
                "System": case.system,
                "Replica": replica,
                "Topology": os.path.relpath(topology, case.case_path),
                "Trajectory": os.path.relpath(trajectory, case.case_path)
                if source == "production" else os.path.relpath(trajectory, output_root),
                "Trajectory Source": source,
                "Status": "OK",
                "Error": "",
            })
        summaries.append({
            "System": case.system,
            "Configured Replicas": case.configured_replicas,
            "Processed Replicas": result.get("replicas_processed", case.configured_replicas),
            "Conductivity (S/m)": result.get("conductivity_s_m"),
            "Self Conductivity (S/m)": result.get("self_conductivity_s_m"),
            "Distinct Conductivity (S/m)": result.get("distinct_conductivity_s_m"),
            "Haven Ratio": result.get("haven_ratio"),
            "Output Directory": system_output_dir,
            "Status": "OK",
            "Error": "",
        })
    except Exception as exc:  # scientific packages expose several backend exception types
        message = str(exc)
        for replica in range(1, case.configured_replicas + 1):
            topology = topologies[replica - 1] if len(topologies) >= replica else ""
            trajectory = trajectories[replica - 1] if len(trajectories) >= replica else ""
            details.append({
                "System": case.system,
                "Replica": replica,
                "Topology": os.path.relpath(topology, case.case_path) if topology else "",
                "Trajectory": os.path.relpath(trajectory, case.case_path)
                if trajectory and source == "production" else os.path.relpath(trajectory, output_root)
                if trajectory else "",
                "Trajectory Source": source,
                "Status": "Error",
                "Error": message,
            })
        summaries.append({
            "System": case.system,
            "Configured Replicas": case.configured_replicas,
            "Processed Replicas": 0,
            "Conductivity (S/m)": None,
            "Self Conductivity (S/m)": None,
            "Distinct Conductivity (S/m)": None,
            "Haven Ratio": None,
            "Output Directory": system_output_dir,
            "Status": "Error",
            "Error": message,
        })
    return DETAIL_HEADERS, details, SUMMARY_HEADERS, summaries
