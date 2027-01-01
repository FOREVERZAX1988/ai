"""Auto-detect internal (C3 onboard) vs external (OBD/USB) pandas for TSK UDS work.

On a comma three (TICI DOS) fitted with an external H7 panda, both USB devices
enumerate as ``3801:ddcc comma.ai panda``. ``panda.is_internal()`` identifies
the onboard F4 ("内置熊"), while ``car_harness_status`` / ``ignition_line`` /
``voltage`` reveal which panda is actually wired to the vehicle.

TSK must read the SecOC key through the panda that is connected to the car's
CAN bus — blindly using ``Panda.list()[0]`` picks the offboard internal panda
and makes every UDS request time out with「未检测到车辆」.
"""

from __future__ import annotations

from typing import Any

from ai.tsk.lib.panda_connect import import_panda_class

POWERED_VOLTAGE_MV = 6000


def _safe_call(panda: Any, method: str, default: Any = None) -> Any:
  try:
    return getattr(panda, method)()
  except Exception:
    return default


def _mcu_name(panda: Any) -> str:
  mcu = _safe_call(panda, "get_mcu_type")
  if mcu is None:
    return ""
  text = str(mcu)
  if "F4" in text:
    return "F4"
  if "H7" in text:
    return "H7"
  return text


def probe_pandas(*, panda_cls: Any = None) -> list[dict[str, Any]]:
  """Probe each USB panda's role and vehicle connection, then release all handles."""
  Panda = panda_cls or import_panda_class()
  entries: list[dict[str, Any]] = []
  for serial in Panda.list():
    panda = None
    try:
      panda = Panda(serial)
      health = panda.health() or {}
      internal = bool(_safe_call(panda, "is_internal", False))
      harness = int(health.get("car_harness_status") or 0)
      ignition = bool(health.get("ignition_line") or False)
      voltage = int(health.get("voltage") or 0)
      entries.append({
        "serial": serial,
        "internal": internal,
        "role": "internal" if internal else "external",
        "role_label": "内置熊" if internal else "外接熊",
        "mcu": _mcu_name(panda),
        "voltage": voltage,
        "car_harness_status": harness,
        "ignition_line": ignition,
        "harness_connected": harness != 0 or ignition,
        "powered": voltage >= POWERED_VOLTAGE_MV,
      })
    except Exception as e:
      entries.append({"serial": serial, "error": str(e)})
    finally:
      if panda is not None:
        try:
          panda.close()
        except Exception:
          pass
  return entries


def selection_score(entry: dict[str, Any]) -> tuple[int, int, int, int]:
  """Rank pandas: wired to harness > powered > external controller > H7."""
  return (
    1 if entry.get("harness_connected") else 0,
    1 if entry.get("powered") else 0,
    1 if not entry.get("internal") else 0,
    1 if entry.get("mcu") == "H7" else 0,
  )


def describe_selection(selection: dict[str, Any]) -> str:
  """Short Chinese description shown in logs and the WebUI result message."""
  all_entries = selection.get("all") or []
  internal = [e for e in all_entries if e.get("internal")]
  external = [e for e in all_entries if not e.get("internal") and "error" not in e]
  parts = []
  if internal:
    parts.append(f"内置熊×{len(internal)}（{', '.join('已接车' if e.get('harness_connected') else '未接车' for e in internal)}）")
  if external:
    parts.append(f"外接熊×{len(external)}（{', '.join('已接车' if e.get('harness_connected') else '未接车' for e in external)}）")
  detected = " + ".join(parts) if parts else "未识别到具体类型"
  return f"自动识别：{detected} → 使用{selection.get('role_label', 'Panda')}抓取"


def select_extraction_panda(*, panda_cls: Any = None) -> tuple[Any, dict[str, Any]]:
  """Open the panda wired to the vehicle and return (handle, selection info)."""
  Panda = panda_cls or import_panda_class()
  entries = probe_pandas(panda_cls=Panda)
  valid = [e for e in entries if "error" not in e]
  if not valid:
    errors = "; ".join(f"{e['serial']}: {e['error']}" for e in entries if "error" in e)
    from ai.tsk.lib.extractor import PandaError

    raise PandaError(f"No panda found: {errors}" if errors else "No panda found")

  valid.sort(key=selection_score, reverse=True)
  for best in valid:
    try:
      panda = Panda(best["serial"])
    except Exception:
      continue
    selection = dict(best)
    selection["all"] = entries
    selection["description"] = describe_selection(selection)
    selection["harness_connected"] = bool(best.get("harness_connected"))
    return panda, selection

  from ai.tsk.lib.extractor import PandaError

  raise PandaError("No panda handle could be opened: " + "; ".join(e["serial"] for e in valid))
