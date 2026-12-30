"""Predeclared finite-pool falsification experiments; no simulator results here."""
from copy import deepcopy
import itertools
import math
import random

from .experiment import default_config as experiment_config, finite_tree, keys, validate_config as validate_experiment
from .robustness import allowed_axes
from .tuning_protocol import THRESHOLDS, digest, input_payload, _integer

METHODS = ("random", "space_filling", "adaptive", "no_allocation", "no_diversity", "no_exploration")
LABELS = dict(random="均匀随机", space_filling="空间覆盖", adaptive="多约束主动搜索",
              no_allocation="消融：不分配约束", no_diversity="消融：不抑制重复区域", no_exploration="消融：无定期全域探索")
TIMES = ("conditions.measurement_delay_s", "disturbance.start_s", "disturbance.pulse_width_s")


def default_config(base=None):
    b = deepcopy(base) if base is not None else experiment_config()
    b["selected_controllers"] = ["PID_aw"]
    b["conditions"]["recovery_mode"] = "tracking_only"
    key = "plant.time_scale" if b["model"] == "transfer_function" else "plant.tau_s" if b["model"] == "first_order" else "plant.mass_kg"
    nominal = b["plant"][key.split(".")[1]]
    duration = b["conditions"]["duration_s"]
    dt = b["conditions"]["dt_s"]
    grid = lambda x: round(x/dt)*dt
    # Timing is an explicit input dimension, while the evaluation window stays fixed.
    b["disturbance"].update(kind="pulse", start_s=grid(.35*duration), pulse_width_s=grid(.1*duration))
    b["conditions"]["recovery_start_s"] = b["conditions"]["evaluation_start_s"]
    return dict(schema="active-config-1.1", base=b, controller="PID_aw",
        axes=[dict(key=key, low=.5*nominal, high=1.8*nominal),
              dict(key="conditions.measurement_delay_s", low=0., high=grid(min(.3,duration*.1))),
              dict(key="disturbance.amplitude", low=-2., high=2.),
              dict(key="disturbance.start_s", low=grid(.1*duration), high=grid(.65*duration)),
              dict(key="disturbance.pulse_width_s", low=grid(.05*duration), high=grid(.2*duration))],
        thresholds=dict(error_max=.25,saturation_max=.1,variation_max=2.),
        methods=list(METHODS), seeds=[1101,1102,1103], pool_size=96, budget=24, initial=6,
        holdout_size=12, exploration_every=4, novelty_radius=.2, max_runs=1000, max_intervals=2_000_000)


def distance(a,b):
    return math.sqrt(sum((x-y)**2 for x,y in zip(a,b))/len(a))


def make_case(c, point, seed, name):
    v = deepcopy(c["base"])
    for key,level in point.items():
        group,field = key.split(".")
        v[group][field] = level
    v["conditions"]["seed"] = seed
    # PRBS waveform seeds are fixed in base; independent noise basis is paired by replicate.
    v = validate_experiment(v)
    return dict(case_id=name, family="active", condition_index=0, input_index=0, seed=seed,
                point=point, run_config=v, input_sha256=digest(input_payload(v)),
                contract_sha256=digest(dict(conditions=v["conditions"],thresholds=c["thresholds"])))


def design(c, seed, size, label, excluded=()):
    """Seeded LHS proposals, grid-aware timing; deduplicate actual sampled inputs."""
    rng = random.Random(f"active-1.1|{seed}|{label}")
    seen = set(excluded)
    result = []
    dt = c["base"]["conditions"]["dt_s"]
    attempts = 0
    while len(result) < size and attempts < 12:
        levels = []
        for axis in c["axes"]:
            column = list(range(size)); rng.shuffle(column)
            levels.append([(i+rng.random())/size for i in column])
        for values in zip(*levels):
            point = {}
            for a,u in zip(c["axes"],values):
                x = a["low"]+(a["high"]-a["low"])*u
                if a["key"] in TIMES:
                    x = min(a["high"],max(a["low"],round(x/dt)*dt))
                point[a["key"]] = x
            case = make_case(c,point,seed,f"{label}{len(result):04d}")
            if case["input_sha256"] in seen: continue
            seen.add(case["input_sha256"])
            case["unit_point"] = [(point[a["key"]]-a["low"])/(a["high"]-a["low"]) for a in c["axes"]]
            result.append(case)
            if len(result) == size: break
        attempts += 1
    if len(result) != size: raise ValueError("实际输入去重后工况不足；扩大有效范围或减少工况池")
    return result


def validate_config(value):
    finite_tree(value); keys(value,default_config(),"主动测试")
    c = deepcopy(value)
    if c["schema"] != "active-config-1.1": raise ValueError("未知主动测试协议")
    c["base"] = validate_experiment(c["base"])
    if c["controller"] not in ("PI","PID_aw","TwoDOF_PID") or c["base"]["selected_controllers"] != [c["controller"]]:
        raise ValueError("固定一个PI/PID族控制器，测试期间不改变参数")
    for key,lo,hi in (("pool_size",8,256),("budget",4,128),("initial",2,32),("holdout_size",1,64),
                      ("exploration_every",2,20),("max_runs",1,1000),("max_intervals",1,2_000_000)):
        _integer(c[key],lo,hi,key)
    if not c["initial"] < c["budget"] <= c["pool_size"]: raise ValueError("需满足初始工况数 < 每种方法预算 ≤ 工况池大小")
    if type(c["novelty_radius"]) not in (int,float) or not 0 < c["novelty_radius"] <= 1: raise ValueError("重复区域半径须在(0,1]内")
    for key,allowed,maximum in (("methods",METHODS,6),("seeds",None,10)):
        items=c[key]
        if not isinstance(items,list) or not 1 <= len(items) <= maximum or len(set(items)) != len(items): raise ValueError(key+"须非空且不重复")
        for x in items:
            if allowed and x not in allowed: raise ValueError("未知方法")
            if key == "seeds": _integer(x,0,2**32-1,"重复种子")
    keys(c["thresholds"],THRESHOLDS,"要求")
    if all(x is None for x in c["thresholds"].values()): raise ValueError("至少声明一项要求")
    for key,x in c["thresholds"].items():
        if x is not None and (type(x) not in (float,int) or x < 0 or key == "saturation_max" and x > 1): raise ValueError("要求阈值无效")
    axes=c["axes"]
    if not isinstance(axes,list) or not 1 <= len(axes) <= 6: raise ValueError("使用1～6条工况轴")
    allowed=set(allowed_axes(c["base"]["model"]))|set(TIMES)
    names=[]; dt=c["base"]["conditions"]["dt_s"]
    for a in axes:
        keys(a,("key","low","high"),"工况范围")
        if a["key"] not in allowed: raise ValueError("工况轴与对象不匹配")
        if any(type(a[k]) not in (float,int) for k in ("low","high")) or a["low"] >= a["high"]: raise ValueError("范围下限须小于上限")
        if a["key"] in TIMES and any(not math.isclose(a[k]/dt,round(a[k]/dt),abs_tol=1e-8,rel_tol=0) for k in ("low","high")): raise ValueError("时序边界须对齐采样周期")
        names.append(a["key"])
    if len(set(names)) != len(names): raise ValueError("工况轴不可重复")
    if any(k.startswith("disturbance.") for k in names):
        if c["base"]["model"]=="transfer_function" and c["base"]["plant"]["disturbance_numerator"] is None: raise ValueError("主动扰动搜索需要声明扰动通道")
        kind=c["base"]["disturbance"]["kind"]
        if kind=="constant" or "disturbance.pulse_width_s" in names and kind!="pulse": raise ValueError("扰动轴必须影响实际波形；持续时间轴使用脉冲")
    # Reject an invalid declared domain, rather than skipping invalid sampled cases.
    for values in itertools.product(*((a["low"],a["high"]) for a in axes)):
        make_case(c,dict(zip(names,values)),c["seeds"][0],"corner")
    count=len(c["seeds"])*(len(c["methods"])*c["budget"]+c["holdout_size"])
    intervals=round(c["base"]["conditions"]["duration_s"]/dt)
    if count>c["max_runs"] or count*intervals>c["max_intervals"]: raise ValueError("全部方法、初始化和独立检查合计超过预算")
    return c


def prepare(value):
    c=validate_config(value)
    plans=[]
    for seed in c["seeds"]:
        pool=design(c,seed,c["pool_size"],"pool")
        holdout=design(c,seed,c["holdout_size"],"holdout",(x["input_sha256"] for x in pool))
        order=list(c["methods"]); random.Random(f"order|{seed}").shuffle(order)
        plans.append(dict(seed=seed,pool=pool,holdout=holdout,method_order=order))
    return dict(config=c,replicates=plans,expected_runs=len(c["seeds"])*(len(c["methods"])*c["budget"]+c["holdout_size"]))
