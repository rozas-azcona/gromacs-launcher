"""Registry of available post-simulation analysis wrappers."""

from .analyses.density import run_density_analysis
from .analyses.molarity import run_molarity_analysis
from .analyses.unwrap import run_unwrap_analysis
from .analyses.speciation import run_speciation_analysis
from .analyses.transport import run_transport_analysis


ANALYSIS_RUNNERS = {
    "density": run_density_analysis,
    "molarity": run_molarity_analysis,
    "unwrap": run_unwrap_analysis,
    "unwrapping": run_unwrap_analysis,
    "unwrapped": run_unwrap_analysis,
    "transport": run_transport_analysis,
    "speciation": run_speciation_analysis,
}
