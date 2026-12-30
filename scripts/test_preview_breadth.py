"""Consistency checks for the development matrix and paired diagnostics."""
import math
import unittest
from collections import Counter
from pathlib import Path

import numpy as np
from scipy.signal import cont2discrete, dlsim

from study_preview_breadth import OUT, OLD, PROTOCOL, PHASES, matrix, sha, read
from measure_preview_breadth import meta, physical, key_without_force, rows, METHODS, PREVIEW
from analyze_breadth_effects import impulse, PERIODS, ARMS


class TestDesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.groups=matrix()
        cls.short=[meta(c) for k in PHASES for c in cls.groups[k]]

    def test_scope(self):
        d=self.groups
        self.assertEqual([len(d[k]) for k in (*PHASES,'long','factor')],[294,100,180,96,12,24])
        self.assertEqual((len(self.short)+12)*len(METHODS)+len(d['factor'])*(len(ARMS)-1),4260)
        self.assertEqual(len(set(map(physical,self.short))),532)
        self.assertEqual({r['index'] for r in self.short},set(range(670)))

    def test_reused_inputs(self):
        d=self.groups
        self.assertEqual([r for r in d['noise'] if r['config']['conditions']['seed']<=331302],d['factor'])
        self.assertEqual(len({v['input_sha256'] for group in d.values() for v in group}),682)

    def test_matching(self):
        bases={key_without_force(v) for v in self.short if not v['amplitude']}
        counts=Counter(v['family'] for v in self.short if v['amplitude'] and key_without_force(v) in bases)
        self.assertEqual(counts,dict(grid=252,edges=80,noise=72))

    def test_constraints(self):
        for row in self.short:
            m,d,a,s,w=physical(row)
            self.assertTrue(.5<=m<=1.8 and d in (0,.02,.04,.06,.08,.1) and -2<=a<=2)
            self.assertTrue(not a or (1.2<=s<=7.8 and .6<=w<=2.4))
            self.assertAlmostEqual(50*s,round(50*s))
            self.assertAlmostEqual(50*w,round(50*w))

    def test_impulse(self):
        for m in (.5,.8125,1.15,1.4875,1.8):
            sys=cont2discrete((np.array([[0,1],[-4/m,-.6/m]]),np.array([[0],[1/m]]),
                               np.eye(2),np.zeros((2,1))),.02)
            target=dlsim(sys,np.r_[1.,np.zeros(600)])[1][:,0]*1000
            np.testing.assert_allclose(impulse(m,600),target,rtol=1e-9,atol=1e-11)

    def test_registered(self):
        if not (OUT/'registration.json').exists():
            self.skipTest('Local archive not available')
        reg=read(OUT/'registration.json')
        self.assertEqual(sha(PROTOCOL),reg['protocol_sha256'])
        self.assertEqual(read(OUT/'design.json')['cases'],self.groups)
        self.assertTrue(set(read(OLD/'observed-after-validation.json')).isdisjoint(
                        x['input_sha256'] for g in self.groups.values() for x in g))


@unittest.skipUnless((OUT/'results-summary.json').exists(),'After all eight independent stage checks')
class TestCompleted(unittest.TestCase):
    def test_short_and_long(self):
        for name,n in [('short',670),('recovery',12)]:
            data=rows(OUT/(name+'-runs.csv'))
            self.assertEqual(Counter(v['method'] for v in data),{m:n for m in METHODS})
            for v in data:
                self.assertEqual(v['passed']=='True',not v['failed_gates'])
                self.assertEqual(v['nrmse']=='',name=='recovery')
                self.assertEqual(v['tail_mm']=='',name=='short')

    def test_ledger(self):
        rr=rows(OUT/'development-metrics.csv')
        obs=read(OUT/'observed-after-development.json')
        self.assertEqual(len(obs),5950)
        self.assertEqual(len(rr),2710)
        self.assertEqual(len({v['input_sha256'] for v in rr}),2710)
        self.assertTrue(all(v['input_sha256'] in obs for v in rr))

    def test_accounting(self):
        a=rows(OUT/'action-attribution.csv')
        self.assertEqual(len(a),670)
        for r in a:
            self.assertLess(float(r['max_error_mm']),1e-7)
            self.assertAlmostEqual(sum(float(r[k+'_mm2s']) for k in PERIODS),float(r['total_mm2s']),places=7)

    def test_posthoc(self):
        r=rows(OUT/'residual-diagnostics.csv')
        self.assertEqual(len(r),670)
        for v,pair in zip(r,rows(OUT/'preview-pairs.csv')):
            self.assertEqual(v['input_sha256'],pair['input_sha256'])
            self.assertEqual(int(v['boost_steps']),int(pair['boost']))
            self.assertLess(float(v['max_reconstruction_error_mm']),1e-7)
            self.assertLessEqual(int(v['above_10mm']),int(v['already_above']))

    def test_indexed_failures(self):
        rr=rows(OUT/'preview-failures.csv')
        self.assertEqual(len(rr),sum(v['status']!='pass' for v in rows(OUT/'preview-pairs.csv')))
        for v in rr:
            self.assertEqual(len(rows(OUT/'failure-details'/('%03d.csv'%int(v['index'])))),600)


if __name__=='__main__':
    unittest.main()
