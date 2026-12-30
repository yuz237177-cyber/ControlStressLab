"""Functional and information-boundary tests, using only development cases."""
from pathlib import Path
import sys
import unittest
from functools import partial
from unittest.mock import patch
import math

from lab_io import ROOT, OUT, OLD, CORE, EXTRA, sha, read, rows, check, params, write
from log_replay import DT, START, STEPS, HEADER, validate, model, identify, run_loop, predict
from controlstresslab.benchmark_design import controller_for
from score import review
import numpy as np
from scipy.signal import cont2discrete


def log(name,i):
    return np.loadtxt(OUT/'development/signals'/f'{name}-{i:03}.csv',skiprows=1,delimiter=',')


class Constant:
    def reset(self):
        self.state=0

    def command(self,r,y,dt):
        return r

    def observe_applied(self,a):
        self.state=a


def factory(name):
    return partial(controller_for,name,params()[name])


class ReplayTests(unittest.TestCase):
    def test_transition(self):
        for mass in (.5,.653,1.15,1.691,1.8):
            aa,ab,ba,bb,bx,bv=model(mass)
            mat=np.array([[0.,1.],[-4/mass,-.6/mass]])
            a,b=cont2discrete((mat,np.array([[0.],[1/mass]]),np.eye(2),np.zeros((2,1))),.02)[:2]
            np.testing.assert_allclose(np.array([aa,ab,ba,bb,bx,bv]),np.r_[a.ravel(),b.ravel()],atol=1e-13)

    def test_delay_and_clipping(self):
        for d in range(6):
            x=np.zeros((600,4))
            x[:,0]=np.arange(600)*DT
            x[75,1]=9.
            result=run_loop(x,d,.5,Constant)
            self.assertEqual(result[75,1],9.)
            self.assertEqual(result[75,2],5.)
            self.assertEqual(np.flatnonzero(result[:,0])[0],76+d)
            self.assertAlmostEqual(result[76+d,0],5*model(.5)[4],places=12)

    def test_zero_excitation(self):
        x=np.zeros((600,4))
        x[:,0]=np.arange(600)*DT
        fit=identify(x,0)
        self.assertEqual((fit.low,fit.high),(.5,1.8))

    def test_no_later_samples_enter_fit(self):
        x=log('PID_aw',35)
        y=x.copy()
        y[START:,1:]=0.
        self.assertEqual(identify(x,5),identify(y,5))

    def test_no_suffix_leakage(self):
        x=log('C34',35)
        y=x.copy()
        y[351:,1:]=0.
        for name in params():
            a,s=predict(x,5,factory(name))
            b,t=predict(y,5,factory(name))
            np.testing.assert_array_equal(a[:,:351],b[:,:351])

    def test_same_controller_identity(self):
        for name in params():
            orig=log(name,35)
            r=run_loop(orig,5,1.15,factory(name))
            np.testing.assert_allclose(r[:,[0,2]],orig[:,2:],atol=1e-9)

    def test_accurate_model(self):
        for name in params():
            for i,d in ((0,0),(35,5),(39,5)):
                x=log('C34',i)
                target=log(name,i)
                alt=run_loop(x,d,.5,factory(name))
                np.testing.assert_allclose(alt[:,[0,2]],target[:,2:],atol=1e-8,rtol=1e-8)

    def test_missing_bad_and_privileged_columns(self):
        x=log('PID_aw',35)
        bad=[x[:-1],np.c_[x,x[:,0]]]
        for column,illegal in ((0,.01),(2,float('nan')),(3,-6.)):
            y=x.copy()
            y[0,column]=illegal
            bad.append(y)
        for y in bad:
            with self.assertRaises(ValueError):
                validate(y,5)
        with self.assertRaises(ValueError):
            validate(x,6)
        with self.assertRaises(ValueError):
            validate(x,1.2)

    def test_no_shared_controller_state(self):
        x=log('PI',78)
        a,_=predict(x,5,factory('PID_aw'))
        b,_=predict(x,5,factory('PID_aw'))
        np.testing.assert_array_equal(a,b)

    def test_order_does_not_use_errors(self):
        g=[dict(index=i,route='a',block='core',fit_mm=i*.1,sensitivity_mm=i%7,
                mass_width_kg=i%3,change_N=i%11) for i in range(240)]
        changed=[dict(v,fit_mm=24-v['fit_mm']) for v in reversed(g)]
        review(g)
        review(changed)
        for a,b in zip(g,reversed(changed)):
            for k in ('sensitivity_mm_rank','mass_width_kg_rank','change_N_rank'):
                self.assertEqual(a[k],b[k])

    def test_throughput(self):
        d=OUT/'development'
        self.assertEqual(len(CORE),6)
        self.assertEqual(len(EXTRA),4)
        self.assertEqual(len(rows(d/'pairs.csv')),6700)
        with (d/'signals/PI-000.csv').open(encoding='utf-8-sig') as f:
            self.assertEqual(tuple(f.readline().strip().split(',')),HEADER)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Use assertions')
    result=unittest.main(exit=False)
    if not result.result.wasSuccessful():
        sys.exit(1)
    d=OUT/'development'
    audit=read(d/'independent-check.json')
    assert audit['passed'] and audit['scores_sha256']==sha(d/'scored.json')
    assert audit['source_sha256']==sha(ROOT/'innovation/independent.py')
    write(d/'development-check.json',dict(passed=True,tests=result.result.testsRun,
          independent_sha256=sha(d/'independent-check.json'),source_sha256=sha(Path(__file__))),immutable=True)
