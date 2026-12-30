"""Refinement selection, held-out isolation, exact pairing and budget checks."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from controlstresslab.active import execute
from controlstresslab.active_design import default_config as active_config
from controlstresslab.experiment import default_config, load_result
from controlstresslab.refinement import default_config as repair_config,prepare,search,select,validate


class RefinementChecks(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        c=active_config(default_config("second_order"));c.update(methods=["random"],pool_size=8,budget=5,initial=2,holdout_size=2,seeds=[511])
        c["base"]["conditions"]["dt_s"]=.02
        self.original=c;self.source=self.root/"source";execute(self.source,c)
        self.config=repair_config();self.config.update(training_cases=4,global_candidates=8,local_candidates=2,
            validation_per_seed=2,validation_seeds=[911],max_runs=200)
    def tearDown(self):self.tmp.cleanup()
    def test_plan_domains_thresholds_and_budget_are_unchanged(self):
        p=prepare(self.source,self.config)
        self.assertEqual(p["active"],self.original)
        self.assertEqual(p["budget"]["total_runs"],108)
        self.assertTrue(set(x["input_sha256"] for x in p["validation"]).isdisjoint(p["observed_input_sha256"]))
        c=deepcopy(self.config);c["max_runs"]=10
        with self.assertRaises(ValueError):prepare(self.source,c)
    def test_complete_freeze_then_paired_validation_without_reselection(self):
        folder=self.root/"search";search(folder,self.source,self.config)
        frozen=(folder/"selection.json").read_bytes();s=load_result(folder)
        self.assertEqual(s["verification"],"校验通过");self.assertEqual(len(s["records"]),40)
        selected=json.loads(frozen)["candidate"]["parameters"]
        out=self.root/"validation";validate(out,folder)
        loaded=load_result(out);self.assertEqual(loaded["verification"],"校验通过");self.assertEqual(len(loaded["records"]),68)
        self.assertEqual((folder/"selection.json").read_bytes(),frozen)
        before={r["stimulus_sha256"]:r for r in loaded["records"] if r["candidate_id"]==0}
        after=[r for r in loaded["records"] if r["candidate_id"]==1]
        for r in after:
            b=before[r["stimulus_sha256"]]
            self.assertEqual(r["input_sha256"],b["input_sha256"])
            self.assertEqual(r["scenario"],b["scenario"])
            self.assertEqual(r["run_config"]["controllers"][1]["parameters"],selected)
        self.assertEqual(loaded["manifest"]["selection_sha256"],s["manifest"].get("selection_sha256",json.loads((folder/"summary.json").read_text())["selection_sha256"]))
        replay=self.root/"replay";validate(replay,folder)
        self.assertEqual(load_result(replay)["manifest"]["observation"],"reproduction_same_frozen_selection")
        with self.assertRaises(ValueError):search(self.root/"another-search",self.source,self.config)
    def test_selection_rejects_validation_records_and_incomplete_candidates(self):
        folder=self.root/"search";search(folder,self.source,self.config);records=load_result(folder)["records"]
        candidates=json.loads((folder/"candidates.json").read_text())
        with self.assertRaises(ValueError):select(candidates,records[:-1],self.original["thresholds"],4)
        records[0]["subset"]="validation"
        with self.assertRaises(ValueError):select(candidates,records,self.original["thresholds"],4)
    def test_changed_source_cannot_launch_frozen_validation(self):
        folder=self.root/"search";search(folder,self.source,self.config)
        (folder/"selection.json").write_text("{}",encoding="utf8")
        with self.assertRaises(ValueError):validate(self.root/"validation",folder)
        self.assertFalse((self.root/"validation").exists())

if __name__=="__main__":unittest.main()
