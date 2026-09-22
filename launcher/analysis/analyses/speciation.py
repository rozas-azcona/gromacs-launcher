"""Launcher adapter for the optional electrolyte-speciation package."""

from __future__ import annotations

import os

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
    "Output Directory",
    "Status",
    "Error",
]

SUMMARY_HEADERS = [
    "System",
    "Configured Replicas",
    "Successful Replicas",
    "Output Directory",
    "Status",
    "Error",
]


def run_speciation_analysis(case, settings: dict):
    """Run speciation independently for each replica as required by its API."""
    config_dir = str(settings.get("_analysis_config_dir", os.getcwd()))
    output_root = str(settings.get("_analysis_output_dir", os.getcwd()))
    system_output_dir = os.path.join(output_root, "speciation", case.system)
    details = []
    successful = 0
    errors = []

    try:
        load_config = import_optional("speciation", "load_config", "speciation")
        run_analysis = import_optional("speciation", "run_analysis", "speciation")
    except Exception as exc:
        for replica in range(1, case.configured_replicas + 1):
            details.append({
                "System": case.system, "Replica": replica, "Topology": "", "Trajectory": "",
                "Output Directory": "", "Status": "Error", "Error": str(exc),
            })
        return DETAIL_HEADERS, details, SUMMARY_HEADERS, [{
            "System": case.system, "Configured Replicas": case.configured_replicas,
            "Successful Replicas": 0, "Output Directory": system_output_dir,
            "Status": "Error", "Error": str(exc),
        }]

    topology_setting = str(settings.get("topology", "4_prod/nvt_run.tpr"))
    trajectory_setting = str(settings.get("trajectory", "4_prod/nvt_run.xtc"))
    for replica in range(1, case.configured_replicas + 1):
        replica_root = os.path.join(case.case_path, f"rep_{replica}")
        topology = resolve_path(topology_setting, replica_root)
        trajectory = resolve_path(trajectory_setting, replica_root)
        replica_output = os.path.join(system_output_dir, f"rep_{replica}")
        error = ""
        status = "OK"
        try:
            if not os.path.isfile(topology):
                raise FileNotFoundError(f"Topology not found: {topology}")
            if not os.path.isfile(trajectory):
                raise FileNotFoundError(f"Trajectory not found: {trajectory}")
            template = load_scientific_template(settings, config_dir, "speciation")
            config = clone_config(template)
            set_nested(config, "analysis", "topology_file", topology)
            set_nested(config, "analysis", "trajectory_file", trajectory)
            set_nested(config, "analysis", "output_dir", replica_output)
            generated_path = os.path.join(replica_output, "speciation_config.toml")
            write_toml(generated_path, config)
            run_analysis(load_config(generated_path))
            successful += 1
        except Exception as exc:  # preserve one visible row per configured replica
            status = "Error"
            error = str(exc)
            errors.append(error)
        details.append({
            "System": case.system,
            "Replica": replica,
            "Topology": os.path.relpath(topology, case.case_path),
            "Trajectory": os.path.relpath(trajectory, case.case_path),
            "Output Directory": replica_output,
            "Status": status,
            "Error": error,
        })

    summary_error = "; ".join(dict.fromkeys(errors))
    return DETAIL_HEADERS, details, SUMMARY_HEADERS, [{
        "System": case.system,
        "Configured Replicas": case.configured_replicas,
        "Successful Replicas": successful,
        "Output Directory": system_output_dir,
        "Status": "OK" if successful == case.configured_replicas else "Incomplete",
        "Error": summary_error,
    }]

