"""Registry of available post-simulation analysis wrappers."""

from .analyses.density import run_density_analysis
from .analyses.molarity import run_molarity_analysis
from .analyses.unwrapping import run_unwrap_analysis


ANALYSIS_RUNNERS = {
    "density": run_density_analysis,
    "molarity": run_molarity_analysis,
    "unwrap": run_unwrap_analysis,
    "unwrapping": run_unwrap_analysis,
    "unwrapped": run_unwrap_analysis,
}
