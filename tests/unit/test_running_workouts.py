import pytest

from garmin_mcp.running_workouts import build_running_workout, summarize

STEPS = [
    {"type": "warmup", "end": {"distance_m": 1000}, "target": {"pace_s_per_km": [345, 360]}},
    {"type": "run", "end": {"distance_m": 6000}, "target": {"hr_bpm": [100, 145]}},
    {"type": "repeat", "count": 6, "steps": [
        {"type": "run", "end": {"time_s": 20}},
        {"type": "recovery", "end": {"time_s": 60}}]},
    {"type": "cooldown", "end": {"lap_button": True}},
]


def test_build():
    w = build_running_workout("t", None, STEPS)
    s = w["workoutSegments"][0]["workoutSteps"]
    assert [x["stepOrder"] for x in s] == [1, 2, 3, 6]
    assert [c["stepOrder"] for c in s[2]["workoutSteps"]] == [4, 5]
    assert s[2]["numberOfIterations"] == 6
    assert (s[0]["targetValueOne"], s[0]["targetValueTwo"]) == (2.7778, 2.8986)  # slow, fast m/s
    assert (s[1]["targetValueOne"], s[1]["targetValueTwo"]) == (100, 145)
    assert s[3]["endCondition"]["conditionTypeKey"] == "lap.button"
    assert summarize(w)[0] == "warmup 1 km, ritmo 5:45-6:00 /km"


@pytest.mark.parametrize("steps", [
    [],
    [{"type": "repeat", "count": 2, "steps": []}],
    [{"type": "repeat", "count": 0, "steps": [{"type": "run", "end": {"time_s": 5}}]}],
    [{"type": "run", "end": {"time_s": 5}, "target": {"hr_bpm": [150, 100]}}],
    [{"type": "run", "end": {"time_s": 5}, "target": {"pace_s_per_km": [400, 300]}}],
    [{"type": "run", "end": {"time_s": 5, "distance_m": 5}}],
    [{"type": "sprint", "end": {"time_s": 5}}],
])
def test_invalid(steps):
    with pytest.raises(ValueError):
        build_running_workout("t", None, steps)
