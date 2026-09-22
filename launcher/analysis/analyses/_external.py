"""Small helpers shared by adapters for optional analysis packages.

The scientific analysis packages are intentionally optional launcher
dependencies.  Keeping their imports inside the adapters means density,
molarity, and unwrapping remain usable on installations that do not have the
heavier MDAnalysis-based packages installed.
"""

from __future__ import annotations

import copy
import json
import os
import tomllib
from typing import Any


def load_scientific_template(settings: dict, config_dir: str, analysis_name: str) -> dict:
    """Load a scientific-package TOML template referenced by launcher settings."""
    configured = settings.get("config_template", settings.get("template", ""))
    if not isinstance(configured, str) or not configured.strip():
        raise ValueError(
            f"analysis.{analysis_name}.config_template must point to a scientific-package TOML template"
        )
    template_path = configured if os.path.isabs(configured) else os.path.join(config_dir, configured)
    if not os.path.isfile(template_path):
        raise FileNotFoundError(f"{analysis_name} analysis template not found: {template_path}")
    with open(template_path, "rb") as template_file:
        return tomllib.load(template_file)


def set_nested(config: dict, section: str, key: str, value: Any) -> None:
    """Set one key in a TOML table, creating the table when needed."""
    table = config.setdefault(section, {})
    if not isinstance(table, dict):
        raise ValueError(f"Scientific template section [{section}] must be a table")
    table[key] = value


def write_toml(path: str, config: dict) -> str:
    """Write the small TOML data model used by the external packages.

    This deliberately supports the values accepted by ``tomllib`` in the
    package templates: scalar values, arrays, inline tables, normal tables,
    and top-level arrays of tables such as ``[[species]]``.
    """
    lines: list[str] = []

    def scalar(value: Any) -> str:
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, str):
            return json.dumps(value)
        if isinstance(value, (int, float)):
            return repr(value)
        if value is None:
            raise ValueError("TOML does not support null values")
        if isinstance(value, list):
            return "[" + ", ".join(scalar(item) for item in value) + "]"
        if isinstance(value, dict):
            return "{" + ", ".join(f"{key} = {scalar(item)}" for key, item in value.items()) + "}"
        raise TypeError(f"Unsupported TOML value: {type(value).__name__}")

    def emit_table(name: str, table: dict) -> None:
        scalar_items = {key: value for key, value in table.items() if not isinstance(value, dict)}
        nested_items = {key: value for key, value in table.items() if isinstance(value, dict)}
        if name:
            lines.append(f"[{name}]")
        for key, value in scalar_items.items():
            lines.append(f"{key} = {scalar(value)}")
        if name and scalar_items:
            lines.append("")
        for key, value in nested_items.items():
            emit_table(f"{name}.{key}" if name else key, value)

    for key, value in config.items():
        if value and isinstance(value, list) and all(isinstance(item, dict) for item in value):
            for item in value:
                lines.append(f"[[{key}]]")
                for item_key, item_value in item.items():
                    lines.append(f"{item_key} = {scalar(item_value)}")
                lines.append("")
        elif isinstance(value, dict):
            emit_table(key, value)
            lines.append("")
        else:
            lines.append(f"{key} = {scalar(value)}")

    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as output_file:
        output_file.write("\n".join(lines).rstrip() + "\n")
    return path


def clone_config(config: dict) -> dict:
    """Return a defensive copy before adapter-specific path overrides."""
    return copy.deepcopy(config)


def resolve_path(path: str, base_dir: str) -> str:
    return path if os.path.isabs(path) else os.path.join(base_dir, path)


def import_optional(module_name: str, import_name: str, analysis_name: str):
    """Import one external callable with an actionable installation error."""
    try:
        module = __import__(module_name, fromlist=[import_name])
        return getattr(module, import_name)
    except (ImportError, AttributeError) as exc:
        raise RuntimeError(
            f"{analysis_name} analysis requires the optional '{module_name}' package; "
            f"install it before enabling analysis.{analysis_name}"
        ) from exc
