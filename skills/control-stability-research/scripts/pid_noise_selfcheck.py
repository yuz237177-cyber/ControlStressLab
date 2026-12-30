"""Analytic behavior checks; no product controller imports."""
import math
from pid_noise_audit import audit


def model(a,b,c,d):return dict(A=a,B=b,C=c,D=d,dt_s=.02)


if __name__=="__main__":
    direct=audit(model([[0.]],[[0.]],[[0.]],[[2.]]))
    assert math.isclose(direct["input_sigma_gain"],2.)
    assert math.isclose(direct["increment_sigma_gain"],math.sqrt(8.))
    ar=audit(model([[.8]],[[1.]],[[1.]],[[0.]]))
    assert math.isclose(ar["input_sigma_gain"]**2,1/(1-.8**2))
    assert math.isclose(ar["increment_sigma_gain"]**2,2/(1+.8))
    # y_k=x_k+n_k includes correlated successive output from the shared noise.
    mixed=audit(model([[.5]],[[1.]],[[1.]],[[1.]]))
    assert math.isclose(mixed["input_sigma_gain"]**2,7/3)
    assert math.isclose(mixed["increment_sigma_gain"]**2,4/3)
    delayed=audit(model([[0.,0.],[1.,0.]],[[1.],[0.]],[[0.,2.]],[[0.]]))
    assert math.isclose(delayed["input_sigma_gain"],direct["input_sigma_gain"])
    assert math.isclose(delayed["increment_sigma_gain"],direct["increment_sigma_gain"])
    for a in (1.,1.01):
        try:audit(model([[a]],[[1.]],[[1.]],[[0.]]))
        except ValueError:pass
        else:raise AssertionError("unresolved/unstable model accepted")
    print("6 analytic noise/covariance checks passed")
