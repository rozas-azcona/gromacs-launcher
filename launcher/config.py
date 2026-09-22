import os
import shutil
import sys

try:
    import tomllib
except ModuleNotFoundError:
    try:
        import tomli as tomllib
    except ModuleNotFoundError as exc:
        raise ModuleNotFoundError(
            "Python < 3.11 requires 'tomli' for TOML config parsing. Install it with: pip install tomli"
        ) from exc


DEFAULT_CONFIG = """# GROMACS launch configuration (TOML)
# Define every molecular species using [[species]] entries.
# The script derives `resname` and `atoms_per_molecule` automatically from each species GRO file.
# Define formulation groups under [groups.*] using species names and stoichiometric coefficients.
# System molar ratios are specified only between groups.
#
# Screened system compositions are defined in [[screening.component_ratios]]
# as weights over groups. Group internal stoichiometry stays in [groups.*].stoichiometric_ratio.
# Force-field choices (species -> ITP file mappings) are screened independently in
# [[screening.force_field]], allowing a Cartesian product of ratios x temperatures x FF sets.

[project_settings]
system_name = "LiFSI_DME_TOL"
output_root = "data"
num_replicas = 1
scripts_dir = "scripts"
density_analysis_script = "density_analysis_tool.py"
density_analysis_time_crop = "600:1000"
# These two production-side values are used during setup to select the
# structure that becomes 4_prod/start.gro. Post-simulation density settings
# belong in analysis_config.toml.
box_size_nm = 15.0
box_scale_factor = 1.5
num_prod_chunks = 4
gmx_modules = [
#    "module purge",
#    "module load bsc/1.0",
#    "module load intel/2024.2",
#    "module load impi/2021.13",
#    "module load mkl/2024.2",
    "module load oneapi/2024.2",
    "module load gromacs/2024.2"
]
conda_env = "mdanalysis"
global_ff_files = ["ffbonded.itp", "ffnonbonded.itp", "forcefield.itp"]
topology_forcefield_include = "forcefield.itp"
template_dir = "mdp_templates"
gmx_executable_path = "/apps/GPP/GROMACS/2024.2/INTEL24.2/IMPI21.13/bin/gmx_mpi"

[system_sizing]
# Options:
#   "target_atoms"      -> estimate counts from target atom count + ratios
#   "reference_component" -> keep a chosen top-level component count fixed (salt or solvent)

#mode = "target_atoms"
#target_atoms = 12000
# To screen independent system sizes in target_atoms mode, use a list:
#target_atoms = [8000, 12000, 16000]
#estimate_box_from_atoms = true # -> if set to true, insert-molecules will use this volume
#atom_number_density_atoms_per_nm3 = 85.0

mode = "reference_component"
# Keep one top-level component count fixed using the same names as in
# [groups.*] (example names are arbitrary):
reference_component_key = "LiFSI_salt"    # or "ZnTFSI2_salt", "Solvents", etc.
reference_component_count = 150
# To screen independent system sizes in reference_component mode, use a list:
#reference_component_count = [100, 150, 200]
estimate_box_from_atoms = false # -> if set to true, insert-molecules will use this volume
atom_number_density_atoms_per_nm3 = 85.0
#
# If estimate_box_from_atoms = false, project_settings.box_size_nm is used.

[screening]
# Component ratio basis = arbitrary weights across groups.
# Example below corresponds to LiFSI_salt:DME_solv:TOL_solv = 1:2:2.
target_temps = [298.15]

[[screening.component_ratios]]
# Weights over groups, not necessarily normalized.
LiFSI_salt = 1.0
DME_solv = 2.0
TOL_solv = 2.0

# Add more entries to screen more total formulations (example with grouped solvents):
# [[screening.component_ratios]]
# LiFSI_salt = 1.0
# Solvents = 1.0

[[screening.force_field]]
name = "ff_set1"
cation = "li.itp"
anion = "fsi.itp"
solvent_1 = "dme_cm5_1.itp"
solvent_2 = "tol_cm5_1.itp"

[[screening.force_field]]
name = "ff_set2"
cation = "li.itp"
anion = "fsi.itp"
solvent_1 = "dme_cm5_09.itp"
solvent_2 = "tol_cm5_09.itp"

[slurm_settings]
account = "cice86"
partition_setup = "gpp"
partition_prod = "gpp"
# Set qos_* only on clusters that require it.
qos_setup = "gp_resa"
qos_prod = "gp_resa"
# Set mem_* only on clusters that require explicit memory requests, for example "64G".
# mem_setup = "64G"
# mem_prod = "128G"
# You can request either total tasks or tasks per node depending on the cluster policy.
# ntasks_setup = 4
# ntasks_prod = 32
time_setup = "02:00:00"
time_prod = "72:00:00"
nodes_setup = 1
ntasks_per_node_setup = 56
cpus_per_task_setup = 2
nodes_prod = 1
ntasks_per_node_prod = 56
cpus_per_task_prod = 2
# Launchers used inside the Slurm allocation. Defaults are safe for serial steps.
# grompp_launcher = "srun -n 1"
# Set a launcher to "" to run the command directly without srun.
# mdrun_launcher_setup = "srun -n 1"
# mdrun_launcher_prod = "srun -n 32"
# Control runtime threading/binding separately from the SBATCH allocation when needed.
# omp_num_threads_setup = "$SLURM_CPUS_PER_TASK"
# omp_num_threads_prod = "1"
# srun_cpus_per_task_prod = "1"
# Optional extra mdrun flags, for example:
# mdrun_args_prod = "-ntmpi 32 -ntomp 1 -npme 8 -dd 4 3 2"

[[species]]
# Species names are arbitrary. Group stoichiometric_ratio references these names.
name = "cation"
gro = "li.gro"

[[species]]
name = "anion"
gro = "fsi_freq.gro"

[[species]]
name = "solvent_1"
gro = "dme.gro"

[[species]]
name = "solvent_2"
gro = "tol.gro"

# Add more species as needed (example):
# [[species]]
# name = "acn"
# gro = "acn.gro"

[groups.LiFSI_salt]
# One unit of the LiFSI salt group contains:
stoichiometric_ratio = { cation = 1, anion = 1 }

# Groups are concrete molecular building blocks, not normalized molar-ratio labels.
# The coefficients below say how many molecules are placed in each group unit.
# Therefore { solvent_1 = 1, solvent_2 = 1 } and { solvent_1 = 5, solvent_2 = 5 }
# have the same internal 1:1 species ratio, but they are not the same group:
# the first group contains 2 molecules per unit, while the second contains 10.
# [[screening.component_ratios]] then weights these complete group units.
[groups.DME_solv]
stoichiometric_ratio = { solvent_1 = 1 }

[groups.TOL_solv]
stoichiometric_ratio = { solvent_2 = 1 }

# Alternative grouped solvent blend example:
# [groups.Solvents]
# stoichiometric_ratio = { solvent_1 = 2, solvent_2 = 1 }

[simulation_settings.press]
ref_p = 10.0
ref_t = 10.0
nsteps = 150000
dt = 0.002

[simulation_settings.conc_opt_press]
ref_p = 10.0
ref_t = 298.15
nsteps = 150000
dt = 0.002

[simulation_settings.conc_opt_npt]
ref_p = 1.0
ref_t = 298.15
nsteps = 1000000
dt = 0.002

[simulation_settings.anneal]
ref_p = 1.0
temp_high = 500.0
annealing_time = "0 200 400 1000"
nsteps = 500000
dt = 0.002

[simulation_settings.prod]
nsteps = 500000
dt = 0.002

[concentration_optimizer]
enabled = false
target_group = "LiFSI_salt"
target_molarity_mol_l = [1.0]
tolerance_mol_l = 0.05
max_iterations = 5
reference_count = 150
box_size_nm = 10.0
initial_ratio_name = "ratio_1"
force_field_name = "ff_set1"
# A scalar remains valid; a list runs every concentration x temperature condition.
temperature = [298.15, 323.15]
output_subdir = "concentration_optimizer"
density_average_fraction = 0.2
max_weight_change_factor = 3.0
initial_density_guess_kg_m3 = 1000.0
density_analysis_tolerance = 0.01
density_analysis_show_points = 20
density_analysis_window_size = 10
density_analysis_mean_threshold = 0.1
density_analysis_distance = 1
density_analysis_min_consecutive_points = 1
density_analysis_time_crop = ""
"""


DEFAULT_ANALYSIS_CONFIG = """# Post-simulation analysis configuration (TOML)
# The production configuration contains the species, groups, screening matrix,
# and replica count. This file contains only analysis/post-processing settings.

[analysis_settings]
production_config = "config.toml"
# Root containing the production case folders. An empty value inherits
# project_settings.output_root from production_config.
output_root = ""
output_subdir = "analysis"
# Leave empty to use project_settings.gmx_executable_path from production_config.
gmx_executable_path = ""

[analysis]
enabled = true

[analysis.unwrap]
enabled = true
# Relative to each rep_<N> directory. One trajectory is written per replica.
trajectory = "4_prod/nvt_run.xtc"
topology = "4_prod/nvt_run.tpr"
group = "System"
pbc = "nojump"

[analysis.molarity]
enabled = true
# Analyze every configured group, or use a list such as ["LiFSI_salt"].
groups = ["LiFSI_salt"]
# Volume source relative to each rep_<N> directory.
structure = "4_prod/start.gro"

# Post-simulation density calculation/extraction settings belong in this file.
[analysis.density]
enabled = true
edr = "4_prod/nvt_run.edr"
trajectory = "4_prod/nvt_run.xtc"
topology = "4_prod/nvt_run.tpr"
average_fraction = 0.2
time_crop = ""
extract = false
num_extract = 1
group = "System"

# Electrolyte transport and speciation are optional adapters around the
# separately installable electrolyte-transport and electrolyte-speciation
# packages.  Enable them only after supplying chemistry-specific templates.
[analysis.transport]
enabled = false
config_template = "analysis_templates/transport.toml"
# Select the raw production trajectory or the output of analysis.unwrap.
trajectory_source = "production" # "production" or "unwrapped"
topology = "4_prod/nvt_run.tpr"
trajectory = "4_prod/nvt_run.xtc"
# Used when trajectory_source = "unwrapped"; relative to analysis output_subdir.
unwrapped_trajectory = "unwrapped/{system}/unwrapped_{replica}.xtc"
# Leave empty to keep the template's [pbc].mode for production trajectories;
# unwrapped trajectories automatically use "none" unless this is overridden.
pbc_mode = ""

[analysis.speciation]
enabled = false
config_template = "analysis_templates/speciation.toml"
topology = "4_prod/nvt_run.tpr"
trajectory = "4_prod/nvt_run.xtc"
"""


DEFAULT_ANALYSIS_TEMPLATE_FILES = {
    "transport.toml": "analysis_templates/transport.toml",
    "speciation.toml": "analysis_templates/speciation.toml",
}


def _ensure_default_analysis_templates(config_dir):
    """Create starter external-analysis templates without overwriting users."""
    template_dir = os.path.join(config_dir, "analysis_templates")
    os.makedirs(template_dir, exist_ok=True)
    created = []
    for filename, relative_source in DEFAULT_ANALYSIS_TEMPLATE_FILES.items():
        destination = os.path.join(template_dir, filename)
        source = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, relative_source))
        if os.path.exists(destination) or not os.path.isfile(source):
            continue
        shutil.copyfile(source, destination)
        created.append(destination)
    return created


def create_default_config(filename):
    """Create a template configuration TOML file if it doesn't exist."""
    with open(filename, "w", encoding="utf-8") as f:
        f.write(DEFAULT_CONFIG)
    print(f"\n[!] Template '{filename}' created.")
    sys.exit(0)


def create_default_analysis_config(filename):
    """Create a template post-simulation analysis configuration."""
    abs_config_path = os.path.abspath(filename)
    config_dir = os.path.dirname(abs_config_path)
    os.makedirs(config_dir, exist_ok=True)
    created_templates = _ensure_default_analysis_templates(config_dir)
    with open(abs_config_path, "w", encoding="utf-8") as f:
        f.write(DEFAULT_ANALYSIS_CONFIG)
    print(f"\n[!] Template '{abs_config_path}' created.")
    for template_path in created_templates:
        print(f"[!] Analysis template '{template_path}' created.")
    sys.exit(0)


def load_config(config_path):
    if not os.path.exists(config_path):
        create_default_config(config_path)
    abs_config_path = os.path.abspath(config_path)
    with open(abs_config_path, "rb") as f:
        cfg = tomllib.load(f)
    cfg["__config_path"] = abs_config_path
    cfg["__config_dir"] = os.path.dirname(abs_config_path)
    return cfg


def load_analysis_config(config_path):
    """Load a dedicated post-simulation analysis configuration."""
    if not os.path.exists(config_path):
        create_default_analysis_config(config_path)
    abs_config_path = os.path.abspath(config_path)
    _ensure_default_analysis_templates(os.path.dirname(abs_config_path))
    with open(abs_config_path, "rb") as f:
        cfg = tomllib.load(f)
    cfg["__config_path"] = abs_config_path
    cfg["__config_dir"] = os.path.dirname(abs_config_path)
    return cfg
