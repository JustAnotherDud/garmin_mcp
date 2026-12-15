"""
Structured running workouts for Garmin Connect MCP Server.

Four tools: create_running_workout, schedule_workout, list_workouts,
delete_workout. They use the garminconnect client (upload/schedule/delete/list).
Registered before workouts.py, so these versions of schedule_workout and
delete_workout win over the older ones there (FastMCP keeps the first name).
"""
import datetime
import json
from typing import Any, Dict, List, Optional

from garmin_mcp import workouts as _workouts

garmin_client = None


def configure(client):
    """Configure the module with the Garmin client instance"""
    global garmin_client
    garmin_client = client


STEP_TYPES = {
    "warmup": 1,
    "cooldown": 2,
    "run": 3,  # Garmin key "interval"
    "recovery": 4,
    "rest": 5,
}
STEP_KEYS = {"run": "interval"}
NO_TARGET = {"workoutTargetTypeId": 1, "workoutTargetTypeKey": "no.target"}
HR_TARGET = {"workoutTargetTypeId": 4, "workoutTargetTypeKey": "heart.rate.zone"}
PACE_TARGET = {"workoutTargetTypeId": 6, "workoutTargetTypeKey": "pace.zone"}
SPORT = {"sportTypeId": 1, "sportTypeKey": "running"}
MAX_STEPS = 50


def _num(v, field: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"{field}: expected a number, got {v!r}")
    return float(v)


def _pair(v, field: str) -> List[float]:
    if not isinstance(v, (list, tuple)) or len(v) != 2:
        raise ValueError(f"{field}: expected [min, max], got {v!r}")
    return [_num(v[0], field), _num(v[1], field)]


def _end(end: Any, path: str) -> tuple:
    if not isinstance(end, dict) or len(end) != 1:
        raise ValueError(
            f"{path}.end: exactly one of {{'distance_m': n}}, {{'time_s': n}}, "
            "{'lap_button': true}"
        )
    kind, val = next(iter(end.items()))
    if kind == "lap_button":
        if val is not True:
            raise ValueError(f"{path}.end.lap_button: must be true")
        return {"conditionTypeId": 1, "conditionTypeKey": "lap.button"}, None
    if kind == "distance_m":
        n = _num(val, f"{path}.end.distance_m")
        key, cid = "distance", 3
    elif kind == "time_s":
        n = _num(val, f"{path}.end.time_s")
        key, cid = "time", 2
    else:
        raise ValueError(f"{path}.end: unknown key '{kind}'")
    if n <= 0:
        raise ValueError(f"{path}.end.{kind}: must be > 0")
    return {"conditionTypeId": cid, "conditionTypeKey": key}, n


def _target(target: Any, path: str) -> tuple:
    """Return (targetType, targetValueOne, targetValueTwo)."""
    if not target:
        return NO_TARGET, None, None
    if not isinstance(target, dict) or len(target) != 1:
        raise ValueError(f"{path}.target: exactly one of hr_bpm or pace_s_per_km")
    kind, val = next(iter(target.items()))
    if kind == "hr_bpm":
        lo, hi = _pair(val, f"{path}.target.hr_bpm")
        if lo <= 0 or lo > hi:
            raise ValueError(f"{path}.target.hr_bpm: need 0 < min <= max, got {val}")
        return HR_TARGET, lo, hi
    if kind == "pace_s_per_km":
        fast, slow = _pair(val, f"{path}.target.pace_s_per_km")
        if fast <= 0 or fast > slow:
            raise ValueError(
                f"{path}.target.pace_s_per_km: need [faster, slower] with "
                f"0 < faster <= slower, got {val}"
            )
        # Garmin pace.zone stores speed in m/s: One = slowest, Two = fastest.
        return PACE_TARGET, round(1000.0 / slow, 4), round(1000.0 / fast, 4)
    raise ValueError(f"{path}.target: unknown key '{kind}'")


def _simple_step(step: Any, path: str, order: int) -> dict:
    if not isinstance(step, dict):
        raise ValueError(f"{path}: expected an object")
    stype = step.get("type")
    if stype not in STEP_TYPES:
        raise ValueError(
            f"{path}.type: '{stype}' invalid; use {sorted(STEP_TYPES)} or 'repeat'"
        )
    end_cond, end_val = _end(step.get("end"), path)
    target_type, one, two = _target(step.get("target"), path)
    out = {
        "type": "ExecutableStepDTO",
        "stepOrder": order,
        "stepType": {"stepTypeId": STEP_TYPES[stype], "stepTypeKey": STEP_KEYS.get(stype, stype)},
        "endCondition": end_cond,
        "targetType": target_type,
    }
    if end_val is not None:
        out["endConditionValue"] = end_val
    if one is not None:
        out["targetValueOne"] = one
        out["targetValueTwo"] = two
    if step.get("note"):
        out["description"] = str(step["note"])
    return out


def build_running_workout(name: str, description: Optional[str], steps: List[dict]) -> dict:
    """Validate steps and build the Garmin workout JSON."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("name: required")
    if not isinstance(steps, list) or not steps:
        raise ValueError("steps: need at least one step")
    order = 0
    out_steps = []
    for i, step in enumerate(steps):
        path = f"steps[{i}]"
        if isinstance(step, dict) and step.get("type") == "repeat":
            count = step.get("count")
            if isinstance(count, bool) or not isinstance(count, int) or count < 1:
                raise ValueError(f"{path}.count: integer >= 1 required")
            inner = step.get("steps")
            if not isinstance(inner, list) or not inner:
                raise ValueError(f"{path}: repeat needs a non-empty 'steps' list")
            order += 1
            group = {
                "type": "RepeatGroupDTO",
                "stepOrder": order,
                "stepType": {"stepTypeId": 6, "stepTypeKey": "repeat"},
                "numberOfIterations": count,
                "endCondition": {"conditionTypeId": 7, "conditionTypeKey": "iterations"},
                "endConditionValue": float(count),
                "smartRepeat": False,
                "workoutSteps": [],
            }
            for j, sub in enumerate(inner):
                if isinstance(sub, dict) and sub.get("type") == "repeat":
                    raise ValueError(f"{path}.steps[{j}]: nested repeat not supported")
                order += 1
                s = _simple_step(sub, f"{path}.steps[{j}]", order)
                s["childStepId"] = 1
                group["workoutSteps"].append(s)
            out_steps.append(group)
        else:
            order += 1
            out_steps.append(_simple_step(step, path, order))
    if order > MAX_STEPS:
        raise ValueError(f"too many steps ({order} > {MAX_STEPS})")
    return {
        "workoutName": name.strip(),
        "description": description or "",
        "sportType": SPORT,
        "workoutSegments": [{
            "segmentOrder": 1,
            "sportType": SPORT,
            "workoutSteps": out_steps,
        }],
    }


def _fmt_end(s: dict) -> str:
    key = s["endCondition"]["conditionTypeKey"]
    v = s.get("endConditionValue")
    if key == "distance":
        return f"{v / 1000:g} km"
    if key == "time":
        return f"{int(v)} s"
    return "lap button"


def _fmt_target(s: dict) -> str:
    key = s["targetType"]["workoutTargetTypeKey"]
    one, two = s.get("targetValueOne"), s.get("targetValueTwo")
    if key == "heart.rate.zone" and one is not None:
        return f", FC {one:g}-{two:g} bpm"
    if key == "pace.zone" and one is not None:
        def mmss(mps):
            t = round(1000 / mps)
            return f"{t // 60}:{t % 60:02d}"
        return f", ritmo {mmss(two)}-{mmss(one)} /km"
    return ""


def summarize(workout: dict) -> List[str]:
    lines = []
    for seg in workout.get("workoutSegments", []):
        for st in seg.get("workoutSteps", []):
            if st.get("type") == "RepeatGroupDTO":
                lines.append(f"{st['numberOfIterations']}x:")
                for sub in st["workoutSteps"]:
                    lines.append(
                        f"  - {sub['stepType']['stepTypeKey']} {_fmt_end(sub)}{_fmt_target(sub)}"
                    )
            else:
                lines.append(f"{st['stepType']['stepTypeKey']} {_fmt_end(st)}{_fmt_target(st)}")
    return lines


def register_tools(app):
    """Register the running-workout tools with the MCP server app"""

    @app.tool()
    async def create_running_workout(
        name: str,
        steps: List[Dict[str, Any]],
        description: Optional[str] = None,
    ) -> str:
        """Create a structured running workout in Garmin Connect (not scheduled).

        Args:
            name: Workout name.
            description: Optional description.
            steps: Ordered list. Each item is either a simple step:
                {"type": "warmup"|"run"|"recovery"|"cooldown"|"rest",
                 "end": {"distance_m": 1000} | {"time_s": 60} | {"lap_button": true},
                 "target": {"hr_bpm": [min, max]} | {"pace_s_per_km": [faster, slower]}  (optional),
                 "note": "text" (optional)}
            or a repeat block (no nesting):
                {"type": "repeat", "count": 6, "steps": [<simple steps>]}

        Example:
            [{"type": "warmup", "end": {"distance_m": 1000}, "target": {"pace_s_per_km": [345, 360]}},
             {"type": "run", "end": {"distance_m": 6000}, "target": {"hr_bpm": [100, 145]}},
             {"type": "repeat", "count": 6, "steps": [
                 {"type": "run", "end": {"time_s": 20}},
                 {"type": "recovery", "end": {"time_s": 60}}]},
             {"type": "cooldown", "end": {"lap_button": true}}]

        Returns the workout_id and a readable summary. Use schedule_workout to put it
        on the calendar.
        """
        try:
            data = build_running_workout(name, description, steps)
        except ValueError as e:
            return json.dumps({"status": "failed", "message": f"Invalid input: {e}"}, indent=2)
        try:
            result = garmin_client.upload_workout(data)
            return json.dumps({
                "status": "success",
                "workout_id": result.get("workoutId"),
                "name": result.get("workoutName", data["workoutName"]),
                "steps": summarize(data),
            }, indent=2)
        except Exception as e:
            return json.dumps({"status": "failed", "message": f"Error creating workout: {e}"}, indent=2)

    @app.tool()
    async def schedule_workout(workout_id: int, date: str) -> str:
        """Schedule a saved workout on the Garmin Connect calendar.

        The watch receives it on its next sync. Scheduling the same workout on the
        same date twice is a no-op.

        Args:
            workout_id: ID from create_running_workout or list_workouts.
            date: YYYY-MM-DD.
        """
        try:
            datetime.date.fromisoformat(date)
            if len(date) != 10:
                raise ValueError
        except ValueError:
            return json.dumps({"status": "failed", "message": f"Invalid date '{date}': expected YYYY-MM-DD"}, indent=2)
        try:
            if _workouts._is_already_scheduled(int(workout_id), date):
                return json.dumps({"status": "success", "workout_id": workout_id,
                                   "date": date, "idempotent": True,
                                   "message": "Already scheduled, no action"}, indent=2)
            result = garmin_client.schedule_workout(workout_id, date)
            return json.dumps({
                "status": "success",
                "workout_id": workout_id,
                "date": date,
                "scheduled_workout_id": (result or {}).get("workoutScheduleId"),
            }, indent=2)
        except Exception as e:
            return json.dumps({"status": "failed", "message": f"Error scheduling workout: {e}"}, indent=2)

    @app.tool()
    async def list_workouts(limit: int = 20) -> str:
        """List saved workouts (id, name, created date), newest first.

        Args:
            limit: Max results (default 20).
        """
        try:
            if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
                return json.dumps({"status": "failed", "message": "limit: integer >= 1 required"}, indent=2)
            items = garmin_client.get_workouts(0, limit)
            return json.dumps({
                "count": len(items),
                "workouts": [
                    {"id": w.get("workoutId"), "name": w.get("workoutName"),
                     "created_date": w.get("createdDate")}
                    for w in items
                ],
            }, indent=2)
        except Exception as e:
            return json.dumps({"status": "failed", "message": f"Error listing workouts: {e}"}, indent=2)

    @app.tool()
    async def delete_workout(workout_id: int) -> str:
        """Delete a saved workout (also removes its calendar entries).

        Args:
            workout_id: ID from list_workouts.
        """
        try:
            garmin_client.delete_workout(workout_id)
            return json.dumps({"status": "success", "workout_id": workout_id}, indent=2)
        except Exception as e:
            return json.dumps({"status": "failed", "workout_id": workout_id,
                               "message": f"Error deleting workout: {e}"}, indent=2)

    return app
