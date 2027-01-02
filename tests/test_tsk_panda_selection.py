import unittest

from ai.tsk.lib.extractor import PandaError
from ai.tsk.lib.panda_selection import describe_selection, probe_pandas, select_extraction_panda


class FakeDevice:
  def __init__(self, serial, *, internal=False, mcu="F4", harness=0, voltage=1500, ignition=False):
    self.serial = serial
    self._internal = internal
    self._mcu = mcu
    self._health = {
      "voltage": voltage,
      "car_harness_status": harness,
      "ignition_line": ignition,
    }
    self.closed = False

  def health(self):
    return dict(self._health)

  def is_internal(self):
    return self._internal

  def get_mcu_type(self):
    return f"McuType.{self._mcu}"

  def close(self):
    self.closed = True


class FakePandaClass:
  _specs = {}
  _busy = set()

  @classmethod
  def register(cls, *devices, busy=()):
    cls._specs = {d.serial: d for d in devices}
    cls._busy = set(busy)
    return cls

  @classmethod
  def list(cls):
    return list(cls._specs)

  def __new__(cls, serial, **kwargs):
    if serial in cls._busy:
      raise OSError("LIBUSB_ERROR_BUSY")
    spec = cls._specs.get(serial)
    if spec is None:
      raise OSError("unknown serial")
    return spec


class TestTskPandaSelection(unittest.TestCase):
  def setUp(self):
    FakePandaClass._specs = {}
    FakePandaClass._busy = set()

  def test_single_internal_connected_selects_internal(self):
    internal = FakeDevice("INTERNAL_F4", internal=True, mcu="F4", harness=1, voltage=12200, ignition=True)
    fake = FakePandaClass.register(internal)
    panda, selection = select_extraction_panda(panda_cls=fake)
    try:
      self.assertEqual(selection["serial"], "INTERNAL_F4")
      self.assertEqual(selection["role"], "internal")
      self.assertEqual(selection["role_label"], "内置熊")
      self.assertTrue(selection["harness_connected"])
      self.assertIn("内置熊", selection["description"])
      self.assertTrue(internal.closed)
    finally:
      panda.close()

  def test_internal_offboard_external_connected_selects_external(self):
    internal = FakeDevice("INTERNAL_F4", internal=True, mcu="F4", harness=0, voltage=154, ignition=False)
    external = FakeDevice("EXTERNAL_H7", internal=False, mcu="H7", harness=1, voltage=12250, ignition=True)
    fake = FakePandaClass.register(internal, external)
    panda, selection = select_extraction_panda(panda_cls=fake)
    try:
      self.assertEqual(selection["serial"], "EXTERNAL_H7")
      self.assertEqual(selection["role"], "external")
      self.assertEqual(selection["role_label"], "外接熊")
      self.assertTrue(selection["harness_connected"])
      self.assertIn("内置熊×1（未接车）", selection["description"])
      self.assertIn("外接熊×1（已接车）", selection["description"])
      self.assertIn("使用外接熊抓取", selection["description"])
      self.assertTrue(internal.closed)
    finally:
      panda.close()

  def test_both_connected_prefers_external_controller(self):
    internal = FakeDevice("INTERNAL_F4", internal=True, mcu="F4", harness=1, voltage=12200, ignition=True)
    external = FakeDevice("EXTERNAL_H7", internal=False, mcu="H7", harness=1, voltage=12200, ignition=True)
    fake = FakePandaClass.register(internal, external)
    panda, selection = select_extraction_panda(panda_cls=fake)
    try:
      self.assertEqual(selection["role"], "external")
      self.assertEqual(selection["serial"], "EXTERNAL_H7")
    finally:
      panda.close()

  def test_busy_panda_is_skipped(self):
    busy = FakeDevice("BUSY_INTERNAL", internal=True, mcu="F4", harness=0)
    external = FakeDevice("EXTERNAL_H7", internal=False, mcu="H7", harness=1, voltage=12200)
    fake = FakePandaClass.register(busy, external, busy=("BUSY_INTERNAL",))
    panda, selection = select_extraction_panda(panda_cls=fake)
    try:
      self.assertEqual(selection["serial"], "EXTERNAL_H7")
      self.assertTrue(any(e.get("error") for e in selection["all"]))
    finally:
      panda.close()

  def test_probe_closes_all_handles(self):
    internal = FakeDevice("INTERNAL_F4", internal=True, mcu="F4", harness=0)
    external = FakeDevice("EXTERNAL_H7", internal=False, mcu="H7", harness=1, voltage=12200)
    fake = FakePandaClass.register(internal, external)
    entries = probe_pandas(panda_cls=fake)
    self.assertEqual(len(entries), 2)
    self.assertTrue(internal.closed)
    self.assertTrue(external.closed)

  def test_description_handles_empty_selection(self):
    self.assertIn("未识别到具体类型", describe_selection({"all": []}))

  def test_no_panda_raises_panda_error(self):
    fake = FakePandaClass.register()
    with self.assertRaises(PandaError):
      select_extraction_panda(panda_cls=fake)


if __name__ == "__main__":
  unittest.main()
