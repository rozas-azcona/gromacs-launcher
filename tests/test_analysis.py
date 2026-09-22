import csv
import math
import os
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from launcher.analysis.analyses.molarity import compute_molarity_mol_l, run_molarity_analysis
from launcher.analysis.analyses.density import run_density_analysis
from launcher.analysis.geometry import parse_gro_box_volume_nm3
from launcher.analysis.models import AnalysisCase
from launcher.analysis.reporting import write_csv
from launcher.analysis.analyses.unwrap import run_unwrap_analysis, unwrap_trajectory
from launcher.analysis.analyses.speciation import run_speciation_analysis
from launcher.analysis.analyses.transport import _trajectory_paths, run_transport_analysis
from launcher.config import load_analysis_config


def write_empty_gro(path, box_line):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as gro_file:
        gro_file.write(f"test\n0\n{box_line}\n")


class GeometryTests(unittest.TestCase):
    def test_orthorhombic_volume(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "box.gro")
            write_empty_gro(path, "2 3 4")
            self.assertEqual(parse_gro_box_volume_nm3(path), 24.0)

    def test_triclinic_volume(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "box.gro")
            write_empty_gro(path, "2 3 4 0 0 0 0 0 0")
            self.assertEqual(parse_gro_box_volume_nm3(path), 24.0)


class MolarityTests(unittest.TestCase):
    def test_reports_each_replica_and_mean_of_valid_molarities(self):
        with tempfile.TemporaryDirectory() as root:
            write_empty_gro(os.path.join(root, "rep_1", "4_prod", "start.gro"), "5 5 5")
            write_empty_gro(os.path.join(root, "rep_2", "4_prod", "start.gro"), "10 10 10")
            case = AnalysisCase("case", root, 3, {"LiFSI_salt": 150})

            detail_headers, details, summary_headers, summaries = run_molarity_analysis(
                case, {"groups": ["LiFSI_salt"]}
            )

            self.assertIn("Molarity (mol/L)", detail_headers)
            self.assertIn("Mean Molarity (mol/L)", summary_headers)
            self.assertEqual(len(details), 3)
            self.assertEqual(details[2]["Status"], "Error")
            self.assertEqual(summaries[0]["Valid Replicas"], 2)
            self.assertEqual(summaries[0]["Status"], "Incomplete")
            expected = (
                compute_molarity_mol_l(150, 125) + compute_molarity_mol_l(150, 1000)
            ) / 2
            self.assertTrue(math.isclose(summaries[0]["Mean Molarity (mol/L)"], expected))


class UnwrappingTests(unittest.TestCase):
    def test_output_omits_replica_directories_and_keeps_replica_number(self):
        with tempfile.TemporaryDirectory() as root:
            for replica in (1, 2):
                prod_dir = os.path.join(root, f"rep_{replica}", "4_prod")
                os.makedirs(prod_dir)
                open(os.path.join(prod_dir, "nvt_run.xtc"), "wb").close()
                open(os.path.join(prod_dir, "nvt_run.tpr"), "wb").close()
            case = AnalysisCase("ratio_1", root, 2, {})

            with patch("launcher.analysis.analyses.unwrap.unwrap_trajectory") as unwrap:
                headers, rows, output_paths = run_unwrap_analysis(
                    case,
                    {"trajectory": "4_prod/nvt_run.xtc", "topology": "4_prod/nvt_run.tpr"},
                    os.path.join(root, "analysis", "unwrapped"),
                )

            self.assertEqual(len(output_paths), 2)
            self.assertEqual(
                output_paths[0], os.path.join(root, "analysis", "unwrapped", "ratio_1", "unwrapped_1.xtc")
            )
            self.assertNotIn("rep_1", output_paths[0])
            self.assertEqual([row["Status"] for row in rows], ["OK", "OK"])
            self.assertEqual(unwrap.call_count, 2)
            self.assertIn("Output Trajectory", headers)

    def test_unwrap_command_selects_requested_group(self):
        with tempfile.TemporaryDirectory() as root:
            trajectory = os.path.join(root, "input.xtc")
            topology = os.path.join(root, "input.tpr")
            output = os.path.join(root, "output.xtc")
            for path in (trajectory, topology):
                open(path, "wb").close()

            completed = type("Completed", (), {"returncode": 0, "stdout": "", "stderr": ""})()
            with patch("launcher.analysis.analyses.unwrap.subprocess.run", return_value=completed) as run:
                unwrap_trajectory(trajectory, topology, output, executable="gmx", group="System")

            command = run.call_args.args[0]
            self.assertEqual(command[:2], ["gmx", "trjconv"])
            self.assertIn("-pbc", command)
            self.assertIn("nojump", command)
            self.assertEqual(run.call_args.kwargs["input"], "System\n")


class DensityTests(unittest.TestCase):
    def test_density_can_extract_selected_frames_without_replica_output_folder(self):
        with tempfile.TemporaryDirectory() as root:
            prod_dir = os.path.join(root, "rep_1", "4_prod")
            os.makedirs(prod_dir)
            for filename in ("nvt_run.edr", "nvt_run.xtc", "nvt_run.tpr"):
                open(os.path.join(prod_dir, filename), "wb").close()
            case = AnalysisCase("ratio_1", root, 1, {})

            with patch(
                "launcher.analysis.analyses.density._read_density",
                return_value=[(0.0, 1000.0), (10.0, 1002.0), (20.0, 1001.0)],
            ), patch("launcher.analysis.analyses.density._extract_frame") as extract:
                headers, rows, output_paths = run_density_analysis(
                    case,
                    {
                        "extract": True,
                        "num_extract": 1,
                        "average_fraction": 1.0,
                    },
                    os.path.join(root, "analysis", "density"),
                )

            self.assertEqual(rows[0]["Status"], "OK")
            self.assertIn("Average Density (kg/m^3)", headers)
            self.assertEqual(len(output_paths), 1)
            self.assertNotIn("rep_1", output_paths[0])
            self.assertEqual(extract.call_count, 1)

    def test_csv_always_contains_readable_headers(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "report.csv")
            headers = ["System", "Volume (nm^3)", "Molarity (mol/L)"]
            write_csv(path, headers, [])
            with open(path, newline="", encoding="utf-8") as csv_file:
                self.assertEqual(next(csv.reader(csv_file)), headers)


class ExternalAnalysisAdapterTests(unittest.TestCase):
    def _template(self, root, name, content):
        path = os.path.join(root, name)
        with open(path, "w", encoding="utf-8") as template:
            template.write(content)
        return path

    def test_transport_can_select_unwrapped_analysis_output(self):
        with tempfile.TemporaryDirectory() as root:
            case = AnalysisCase("ratio_1", os.path.join(root, "case"), 2, {})
            source, topologies, trajectories = _trajectory_paths(
                case,
                {
                    "trajectory_source": "unwrapped",
                    "_analysis_output_dir": os.path.join(root, "analysis"),
                },
            )

            self.assertEqual(source, "unwrapped")
            self.assertEqual(
                trajectories,
                [
                    os.path.join(root, "analysis", "unwrapped", "ratio_1", "unwrapped_1.xtc"),
                    os.path.join(root, "analysis", "unwrapped", "ratio_1", "unwrapped_2.xtc"),
                ],
            )
            self.assertEqual(
                topologies[0], os.path.join(root, "case", "rep_1", "4_prod", "nvt_run.tpr")
            )

    def test_transport_adapter_passes_all_replicas_to_scientific_package(self):
        with tempfile.TemporaryDirectory() as root:
            case_root = os.path.join(root, "case")
            for replica in (1, 2):
                production = os.path.join(case_root, f"rep_{replica}", "4_prod")
                os.makedirs(production)
                for filename in ("nvt_run.tpr", "nvt_run.xtc"):
                    open(os.path.join(production, filename), "wb").close()
            template = self._template(root, "transport.toml", """[files]\ntopology = \"old.tpr\"\ntrajectory = \"old.xtc\"\n[system]\ntemperature_K = 298.15\n[pbc]\nmode = \"none\"\n""")
            case = AnalysisCase("ratio_1", case_root, 2, {})
            received = {}

            def run_package(config_path):
                with open(config_path, "rb") as config_file:
                    received["config"] = tomllib.load(config_file)
                return {
                    "replicas_processed": 2,
                    "conductivity_s_m": 1.0,
                    "self_conductivity_s_m": 0.5,
                    "distinct_conductivity_s_m": 0.5,
                    "haven_ratio": 0.5,
                }

            settings = {
                "config_template": template,
                "_analysis_config_dir": root,
                "_analysis_output_dir": os.path.join(root, "analysis"),
            }
            with patch("launcher.analysis.analyses.transport.import_optional", return_value=run_package):
                headers, details, summary_headers, summaries = run_transport_analysis(case, settings)

            self.assertEqual(len(received["config"]["files"]["trajectories"]), 2)
            self.assertEqual([row["Status"] for row in details], ["OK", "OK"])
            self.assertEqual(summaries[0]["Conductivity (S/m)"], 1.0)
            self.assertIn("Trajectory Source", headers)
            self.assertIn("Status", summary_headers)

    def test_speciation_adapter_runs_one_generated_config_per_replica(self):
        with tempfile.TemporaryDirectory() as root:
            case_root = os.path.join(root, "case")
            for replica in (1, 2):
                production = os.path.join(case_root, f"rep_{replica}", "4_prod")
                os.makedirs(production)
                for filename in ("nvt_run.tpr", "nvt_run.xtc"):
                    open(os.path.join(production, filename), "wb").close()
            template = self._template(root, "speciation.toml", """[analysis]\ntopology_file = \"old.tpr\"\ntrajectory_file = \"old.xtc\"\n[[species]]\nname = \"FSI\"\ntarget_sel = \"resname FSI\"\ntarget_mode = \"residue_com\"\n""")
            case = AnalysisCase("ratio_1", case_root, 2, {})
            generated = []

            def load_package(path):
                generated.append(path)
                return object()

            settings = {
                "config_template": template,
                "_analysis_config_dir": root,
                "_analysis_output_dir": os.path.join(root, "analysis"),
            }
            with patch(
                "launcher.analysis.analyses.speciation.import_optional",
                side_effect=[load_package, lambda config: None],
            ):
                # The adapter imports both callables once, then invokes them.
                headers, details, summary_headers, summaries = run_speciation_analysis(case, settings)

            self.assertEqual(len(generated), 2)
            self.assertEqual([row["Status"] for row in details], ["OK", "OK"])
            self.assertEqual(summaries[0]["Successful Replicas"], 2)
            self.assertIn("Output Directory", headers)
            self.assertIn("Successful Replicas", summary_headers)

    def test_missing_analysis_config_creates_editable_templates(self):
        with tempfile.TemporaryDirectory() as root:
            config_path = os.path.join(root, "analysis_config.toml")
            with self.assertRaises(SystemExit):
                load_analysis_config(config_path)

            template_dir = os.path.join(root, "analysis_templates")
            self.assertTrue(os.path.isfile(os.path.join(template_dir, "transport.toml")))
            self.assertTrue(os.path.isfile(os.path.join(template_dir, "speciation.toml")))
            with open(os.path.join(template_dir, "transport.toml"), "rb") as transport_file:
                self.assertIn("ions", tomllib.load(transport_file))
            with open(os.path.join(template_dir, "speciation.toml"), "rb") as speciation_file:
                self.assertEqual(len(tomllib.load(speciation_file)["species"]), 4)


if __name__ == "__main__":
    unittest.main()
