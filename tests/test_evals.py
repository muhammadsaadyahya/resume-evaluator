import importlib.util
import json

from conftest import ROOT

spec = importlib.util.spec_from_file_location("run_evals", ROOT / "evals" / "run_evals.py")
run_evals = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_evals)


def test_band():
    bands = {"strong": 70, "partial": 45}
    assert [run_evals.band(s, bands) for s in (90, 70, 69.9, 45, 10)] == ["strong", "strong", "partial", "partial", "weak"]


def test_pairwise_accuracy():
    rows = [{"job": "j", "label": "strong", "s": 90}, {"job": "j", "label": "partial", "s": 60},
            {"job": "j", "label": "weak", "s": 60}, {"job": "k", "label": "weak", "s": 99}]
    # pairs in job j: strong>partial ok, strong>weak ok, partial vs weak tie = 0.5 -> 2.5/3
    assert abs(run_evals.pairwise_accuracy(rows, "s") - 2.5 / 3) < 1e-9


def test_cases_file_is_consistent():
    spec_ = json.loads((ROOT / "evals" / "cases.json").read_text(encoding="utf-8"))
    ids = [c["id"] for c in spec_["cases"]]
    assert len(ids) == len(set(ids)) >= 10
    for c in spec_["cases"]:
        assert c["label"] in {"strong", "partial", "weak"}
        assert (ROOT / "evals" / "cvs" / f"{c['cv']}.txt").exists()
        assert (ROOT / "evals" / "jobs" / f"{c['job']}.txt").exists()
