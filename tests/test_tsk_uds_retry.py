import unittest
from unittest.mock import patch

from ai.tsk.lib.extractor import retry_uds_call


class TransientTimeout(Exception):
  pass


class HardNegativeResponse(Exception):
  pass


class RetryUdsCallTests(unittest.TestCase):
  def test_success_first_attempt_does_not_drain(self):
    drained = []
    result = retry_uds_call(lambda: "ok", drain=lambda: drained.append(1),
                            transient_exceptions=(TransientTimeout,))
    self.assertEqual(result, "ok")
    self.assertEqual(drained, [])

  def test_retries_transient_timeout_with_drain(self):
    drained = []
    calls = []

    def fn():
      calls.append(1)
      if len(calls) < 3:
        raise TransientTimeout("timeout waiting for response")
      return "recovered"

    with patch("ai.tsk.lib.extractor.time.sleep"):
      result = retry_uds_call(fn, attempts=3, drain=lambda: drained.append(1),
                              transient_exceptions=(TransientTimeout,))
    self.assertEqual(result, "recovered")
    self.assertEqual(len(calls), 3)
    self.assertEqual(len(drained), 2)

  def test_exhausted_retries_raise_last_error(self):
    drained = []
    with patch("ai.tsk.lib.extractor.time.sleep"):
      with self.assertRaises(TransientTimeout) as ctx:
        retry_uds_call(lambda: (_ for _ in ()).throw(TransientTimeout("still lost")),
                       attempts=3, drain=lambda: drained.append(1),
                       transient_exceptions=(TransientTimeout,))
    self.assertEqual(str(ctx.exception), "still lost")
    self.assertEqual(len(drained), 3)

  def test_non_transient_negative_response_is_not_retried(self):
    drained = []
    calls = []

    def fn():
      calls.append(1)
      raise HardNegativeResponse("conditions not correct")

    with self.assertRaises(HardNegativeResponse):
      retry_uds_call(fn, attempts=3, drain=lambda: drained.append(1),
                     transient_exceptions=(TransientTimeout,))
    self.assertEqual(len(calls), 1)
    self.assertEqual(drained, [])


if __name__ == "__main__":
  unittest.main()
