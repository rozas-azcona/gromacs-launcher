import tempfile
import unittest
from pathlib import Path

from launcher.concentration_optimizer import iteration_stage_inputs
from launcher.system_setup import prepare_replica_stage_inputs


class TopologyMoleculeNameTests(unittest.TestCase):
    def test_all_stages_use_active_itp_molecule_type_instead_of_residue(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inputs = root / "inputs"
            templates = root / "mdp_templates"
            inputs.mkdir()
            templates.mkdir()
            (inputs / "forcefield.itp").write_text("; force field\n")
            (inputs / "solvent.gro").write_text(
                "Solvent\n1\n    1RES     C1    1   0.000   0.000   0.000\n1 1 1\n"
            )
            for name in ("min", "press", "anneal", "nvt_run", "npt"):
                (templates / f"{name}.mdp").write_text("integrator = md\n")
            stage_settings = {"ref_t": 300, "ref_p": 1, "nsteps": 10, "dt": 0.002}
            cfg = {
                "__config_dir": tmp,
                "project_settings": {"global_ff_files": ["forcefield.itp"]},
                "simulation_settings": {
                    "press": stage_settings,
                    "conc_opt_npt": stage_settings,
                    "prod": stage_settings,
                    "anneal": dict(stage_settings, annealing_time="0 1 2 3", temp_high=400),
                },
            }
            species = {"solvent": {"gro": "solvent.gro", "resname": "RES"}}
            # Switching the selected force field must also switch the topology name.
            for molecule_name in ("Solvent_FF_A", "Solvent_FF_B"):
                with self.subTest(molecule_name=molecule_name):
                    itp_name = f"{molecule_name}.itp"
                    (inputs / itp_name).write_text(
                        "; Residue and molecule type deliberately differ\n"
                        "[ moleculetype ] ; topology identifier\n"
                        "; name nrexcl\n"
                        f"{molecule_name} 3 ; molecule name\n"
                        "[ atoms ]\n1 C 1 RES C1 1 0.0 12.0\n"
                    )
                    active_itps = {"solvent": itp_name}
                    prepare_replica_stage_inputs(
                        root / "replica", cfg, ["solvent"], active_itps,
                        species, {"solvent": 7}, 300, "test system",
                    )
                    iteration_stage_inputs(
                        root / "iteration", cfg, ["solvent"], active_itps,
                        species, {"solvent": 7}, "test system", 300,
                    )
                    for run, stages in (
                        ("replica", ("1_min", "2_press", "3_anneal", "4_prod")),
                        ("iteration", ("1_min", "2_press", "3_npt")),
                    ):
                        for stage in stages:
                            topology = (root / run / stage / "topol.top").read_text()
                            self.assertIn(f'#include "{itp_name}"', topology)
                            self.assertEqual(
                                topology.split("[ molecules ]", 1)[1].split(),
                                [molecule_name, "7"],
                            )


if __name__ == "__main__":
    unittest.main()
