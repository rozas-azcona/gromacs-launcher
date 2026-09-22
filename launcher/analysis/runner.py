"""Configuration-driven dispatcher for post-simulation analyses."""

import os

from ..case_matrix import (
    build_case_contexts,
    build_master_combos,
    discover_groups,
    normalize_species_config,
    resolve_system_size,
)
from ..config import load_analysis_config, load_config
from ..paths import get_inputs_dir, get_output_root, resolve_project_path
from .models import AnalysisCase
from .registry import ANALYSIS_RUNNERS
from .reporting import write_csv


def _build_cases(cfg, output_root=None):
    species_cfg = normalize_species_config(cfg["species"], inputs_dir=get_inputs_dir(cfg))
    group_defs, group_keys, order = discover_groups(cfg, species_cfg)
    output_root = get_output_root(cfg) if output_root is None else output_root
    contexts = build_case_contexts(build_master_combos(cfg, group_keys, order), order, group_keys, output_root)
    replica_count = int(cfg["project_settings"]["num_replicas"])
    for context in contexts:
        _, sizing_info = resolve_system_size(
            cfg,
            species_cfg,
            order,
            group_defs,
            group_keys,
            context.ratio_entry["weights"],
            context.sizing_entry,
        )
        yield AnalysisCase(
            system=context.label,
            case_path=context.sys_path,
            configured_replicas=replica_count,
            group_counts=sizing_info["component_counts"],
        )


def _load_analysis_inputs(config_path):
    """Return (analysis config, production config, data root, output root).

    A dedicated analysis config references the production config and may
    override its data root.
    """
    analysis_cfg = load_analysis_config(config_path)
    if "analysis_settings" not in analysis_cfg:
        raise ValueError(
            "The analysis configuration must contain [analysis_settings] and must not be a production config"
        )
    production_sections = {
        "project_settings",
        "system_sizing",
        "screening",
        "slurm_settings",
        "species",
        "groups",
        "simulation_settings",
        "concentration_optimizer",
    }
    duplicated_sections = sorted(production_sections.intersection(analysis_cfg))
    if duplicated_sections:
        raise ValueError(
            "analysis_config.toml must contain analysis settings only; "
            f"move production sections out: {', '.join(duplicated_sections)}"
        )

    settings = analysis_cfg["analysis_settings"]
    production_path = settings.get("production_config", "config.toml")
    if not isinstance(production_path, str) or not production_path.strip():
        raise ValueError("analysis_settings.production_config must be a non-empty path")
    production_path = resolve_project_path(analysis_cfg, production_path)
    production_cfg = load_config(production_path)

    configured_root = settings.get("output_root", settings.get("data_origin", ""))
    if configured_root in (None, ""):
        data_root = get_output_root(production_cfg)
    else:
        data_root = resolve_project_path(analysis_cfg, configured_root)
    output_subdir = str(settings.get("output_subdir", "analysis")).strip()
    if not output_subdir:
        raise ValueError("analysis_settings.output_subdir must be a non-empty path")
    return analysis_cfg, production_cfg, data_root, os.path.join(data_root, output_subdir)


def run_analysis(config_path):
    analysis_file_cfg, production_cfg, data_root, output_dir = _load_analysis_inputs(config_path)
    cfg = production_cfg
    analysis_cfg = analysis_file_cfg.get("analysis", {})
    if not analysis_cfg.get("enabled", False):
        raise ValueError("Post-simulation analysis is disabled; set [analysis].enabled = true")

    enabled = [
        (name, settings)
        for name, settings in analysis_cfg.items()
        if name in ANALYSIS_RUNNERS and isinstance(settings, dict) and settings.get("enabled", False)
    ]
    if not enabled:
        raise ValueError("No post-simulation analyses are enabled")

    written = []
    cases = list(_build_cases(cfg, output_root=data_root))
    # Unwrapped trajectories are an input dependency of transport when the
    # user selects trajectory_source = "unwrapped".  Execute unwrap first
    # regardless of the order of tables in the TOML file.
    enabled.sort(key=lambda item: 0 if item[0] in {"unwrap", "unwrapping", "unwrapped"} else 1)
    for name, settings in enabled:
        if name in {"density", "unwrap", "unwrapping", "unwrapped"}:
            detail_headers = []
            details = []
            for case in cases:
                processing_settings = dict(settings)
                configured_executable = analysis_file_cfg.get("analysis_settings", {}).get(
                    "gmx_executable_path", ""
                )
                if not processing_settings.get("gmx_executable_path") and configured_executable:
                    processing_settings["gmx_executable_path"] = configured_executable
                headers, case_details, output_paths = ANALYSIS_RUNNERS[name](
                    case,
                    processing_settings,
                    os.path.join(output_dir, "density" if name == "density" else "unwrapped"),
                    executable=cfg["project_settings"].get("gmx_executable_path", "gmx_mpi"),
                )
                detail_headers = headers
                details.extend(case_details)
                written.extend(output_paths)
            if detail_headers:
                report_name = "density" if name == "density" else "unwrapped"
                written.append(
                    write_csv(
                        os.path.join(output_dir, f"{report_name}_per_replica.csv"), detail_headers, details
                    )
                )
            continue
        detail_headers = summary_headers = None
        details = []
        summaries = []
        for case in cases:
            processing_settings = dict(settings)
            processing_settings["_analysis_config_dir"] = analysis_file_cfg["__config_dir"]
            processing_settings["_analysis_output_dir"] = output_dir
            detail_headers, case_details, summary_headers, case_summaries = ANALYSIS_RUNNERS[name](
                case, processing_settings
            )
            details.extend(case_details)
            summaries.extend(case_summaries)
        detail_path = write_csv(os.path.join(output_dir, f"{name}_per_replica.csv"), detail_headers, details)
        summary_path = write_csv(os.path.join(output_dir, f"{name}_summary.csv"), summary_headers, summaries)
        written.extend([detail_path, summary_path])
    return written
