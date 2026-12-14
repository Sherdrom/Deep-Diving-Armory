"""Probe host policy. Use one monitor per batch and replay samples in log order."""
import math


# kern.memorystatus_vm_pressure_level returns dispatch pressure flags.
NORMAL, WARNING, CRITICAL = 1, 2, 4
CRITICAL_GRACE_SECONDS = 5.0

# A new batch, process or world must not start under critical pressure.
ADMISSION = frozenset({
    "preseal", "batch.before", "private.start", "private.ready", "intent",
    "host.before_open", "dispatch", "peer.account", "gate.send",
})


class PressureGuard:
    """Classify a single kernel reading. The caller retains the first failure.

    Call observe under the same lock as the journal append. Pass a monotonic
    timestamp recorded with the reading, including when replaying the journal.
    Unrelated hard limits (disk, process RSS, deadlines) apply on every sample.
    """

    def __init__(self):
        self._since = None
        self._last = None

    def observe(self, level, at, site):
        if (type(at) not in (int, float) or not math.isfinite(at) or at < 0
                or (self._last is not None and at < self._last)):
            raise ValueError("pressure sample clock")
        self._last = at
        if type(level) is not int or level not in (NORMAL, WARNING, CRITICAL):
            return "invalid"
        if level != CRITICAL:
            self._since = None
            return "warning" if level == WARNING else "normal"
        if self._since is None:
            self._since = at
        if site in ADMISSION or at - self._since >= CRITICAL_GRACE_SECONDS:
            return "critical-stop"
        return "critical-grace"


def blocks_pressure(decision):
    return decision not in ("normal", "warning", "critical-grace")
