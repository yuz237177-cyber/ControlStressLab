"""Separately bounded action/estimation followup using the saved pilot cases."""
import itertools
from pathlib import Path
import refine_preview_pulse as study

if __name__=='__main__':
    parameters=[dict(ridge=r,move_weight=w,start_penalty=0.,solver='bvls',solver_iterations=200) for r,w in itertools.product((.01,.1,.25),(1e-7,1e-6,1e-5))]
    study.run(study.ROOT/'outputs/preview-pulse-action-2026-11-03',study.ROOT/'docs/PREVIEW_PULSE_ACTION_PROTOCOL.md',parameters,Path(__file__))
