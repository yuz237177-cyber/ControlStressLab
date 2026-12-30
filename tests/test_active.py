"""Budget, isolation, deterministic acquisition and failure-preserving research checks."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from controlstresslab.active import execute
from controlstresslab.active_design import default_config, prepare, validate_config
from controlstresslab.active_sampling import choose, margins
from controlstresslab.experiment import load_result, Cancelled


def small():
    c=default_config();c.update(pool_size=8,budget=5,initial=2,holdout_size=2,seeds=[101])
    c["base"]["conditions"]["dt_s"]=.05
    c["base"]["conditions"]["duration_s"]=8.
    c["base"]["conditions"]["recovery_start_s"]=.5
    c["base"]["disturbance"].update(start_s=2.,pulse_width_s=1.)
    c["axes"]=[dict(key="plant.tau_s",low=.5,high=2.),dict(key="conditions.measurement_delay_s",low=0.,high=.3),
        dict(key="disturbance.amplitude",low=-2.,high=2.),dict(key="disturbance.start_s",low=1.,high=4.),
        dict(key="disturbance.pulse_width_s",low=.5,high=1.5)]
    return c


class ActiveChecks(unittest.TestCase):
    def test_predeclared_domains_alignment_and_real_input_deduplication(self):
        p=prepare(small());q=prepare(small());self.assertEqual(p,q)
        r=p["replicates"][0];pool=r["pool"];hold=r["holdout"]
        self.assertEqual(len({x["input_sha256"] for x in pool+hold}),10)
        for x in pool:
            for a in small()["axes"]:
                self.assertLessEqual(a["low"],x["point"][a["key"]]);self.assertLessEqual(x["point"][a["key"]],a["high"])
        c=small();c["axes"][3]["high"]=7.5
        with self.assertRaises(ValueError):prepare(c)
        c=small();c["max_runs"]=31
        with self.assertRaises(ValueError):prepare(c)
        c=small();c["axes"][1]["high"]=.31
        with self.assertRaisesRegex(ValueError,"对齐"):prepare(c)
        c=small();c["axes"]= [dict(key="disturbance.pulse_width_s",low=.5,high=.55)]
        with self.assertRaisesRegex(ValueError,"去重"):prepare(c)

    def test_thresholds_failure_and_invalid_metrics_are_not_fake_large_scores(self):
        thresholds=dict(error_max=0.,saturation_max=.1,variation_max=None)
        m=dict(status="completed",normalized_rmse=.2,saturation_fraction=.05)
        self.assertEqual(margins(m,thresholds),dict(error_max=.2,saturation_max=-.5))
        m["status"]="failed"
        self.assertTrue(all(v is None for v in margins(m,thresholds).values()))
        for value in (float("nan"),True,-1):
            c=small();c["thresholds"]["error_max"]=value
            with self.assertRaises(ValueError):validate_config(c)

    def test_sampler_pure_no_future_outcomes_and_allocation_ablation(self):
        c=small();c.update(initial=2,exploration_every=20)
        pool=prepare(c)["replicates"][0]["pool"]
        obs=[dict(pool_index=i,unit_point=pool[i]["unit_point"],margins=dict(error_max=.5,saturation_max=-.1,variation_max=-.3),signature=None) for i in (0,1,2)]
        before=deepcopy((pool,obs))
        i,d=choose(pool,obs,"adaptive",c,101)
        self.assertNotIn(i,(0,1,2));self.assertIn(d["focus"],("saturation_max","variation_max"))
        self.assertEqual(choose(pool,obs,"adaptive",c,101),(i,d));self.assertEqual((pool,obs),before)
        _,a=choose(pool,obs,"no_allocation",c,101);self.assertIsNone(a["focus"])
        obs[0]["signature"]="some_failure";c["novelty_radius"]=1.
        _,d=choose(pool,obs,"no_diversity",c,101);self.assertEqual(d["repeat_penalty"],0)

    def test_end_to_end_equal_budget_shared_prefix_holdout_isolation_and_raw_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            c=small();output=Path(tmp)/"run";execute(output,c)
            loaded=load_result(output);self.assertEqual(loaded["verification"],"校验通过")
            records=loaded["records"];self.assertEqual(len(records),32)
            summaries=json.loads((output/"summary.json").read_text(encoding="utf8"))
            self.assertEqual(summaries["budget"]["actual_runs"],32)
            prefixes=[]
            for method in c["methods"]:
                group=sorted([r for r in records if r["method"]==method],key=lambda r:r["step"])
                self.assertEqual(len(group),5);self.assertEqual(len({r["pool_index"] for r in group}),5)
                prefixes.append([r["stimulus_sha256"] for r in group[:2]])
                self.assertTrue(all(r["controller"]==group[0]["controller"] for r in group))
                self.assertEqual([r["decision"]["observations_available"] for r in group],list(range(5)))
            self.assertTrue(all(p==prefixes[0] for p in prefixes))
            holdout={r["stimulus_sha256"] for r in records if r["subset"]=="holdout"}
            self.assertTrue(holdout.isdisjoint(r["stimulus_sha256"] for r in records if r["subset"]=="search"))
            # Poison independent-check metrics: search summaries must remain identical.
            poisoned=deepcopy(records)
            for r in poisoned:
                if r["subset"]=="holdout":r["metrics"]["normalized_rmse"]=1e9
            from controlstresslab.active_sampling import summarize
            self.assertEqual(summarize(records,c)["groups"],summarize(poisoned,c)["groups"])
            self.assertTrue(all((output/r["trace_file"]).is_file() for r in records))
            self.assertTrue((output/"source/active_sampling.py").is_file())
            (output/records[0]["trace_file"]).write_text("changed",encoding="utf8")
            self.assertEqual(load_result(output)["verification"],"校验不一致")

    def test_cancel_retains_partial_records_without_complete_conclusions(self):
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/"run"
            def cancel():
                return len(list((output/"runs").glob("*.json")))>=1 if output.exists() else False
            with self.assertRaises(Cancelled):execute(output,small(),should_cancel=cancel)
            state=json.loads((output/"status.json").read_text(encoding="utf8"))
            self.assertFalse(state["artifacts_complete"]);self.assertEqual(state["written_runs"],1)
            self.assertFalse((output/"summary.json").exists())

    def test_failed_simulation_is_retained_not_silently_skipped(self):
        # A real low output bound drives the existing engine's failure path.
        c=small();c["base"]["conditions"]["output_bound"]=.001;c["methods"]=["adaptive"]
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/"run";_,count=execute(output,c)
            self.assertEqual(count,7)
            s=json.loads((output/"summary.json").read_text(encoding="utf8"))
            self.assertEqual(s["groups"][0]["run_failures"],5)
            self.assertIsNone(s["groups"][0]["first_violation_at"])
            self.assertEqual(load_result(output)["verification"],"校验通过")

if __name__=="__main__":unittest.main()
