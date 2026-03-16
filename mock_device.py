import random
import threading
from typing import Optional, Tuple


class InteractiveMockDevice:
    """Interactive mock Hioki device driven by explicit probe toggle.

    Returns (acir_mOhm, ocv_V) while probing is active, None otherwise.
    Call set_probing(True) to start a measurement, set_probing(False) to lift.
    """

    def __init__(
        self,
        ocv_normal: float = 2.037,
        ocv_outlier: float = 1.84,
        acir_base: float = 28.4,
        acir_outlier: float = 42.6,  # > acir_base * acir_outlier_multiplier (1.3)
        ocv_jitter: float = 0.0005,
        acir_jitter: float = 0.02,
        random_seed: Optional[int] = None,
    ) -> None:
        self.ocv_normal = ocv_normal
        self.ocv_outlier = ocv_outlier
        self.acir_base = acir_base
        self.acir_outlier = acir_outlier
        self.ocv_jitter = ocv_jitter
        self.acir_jitter = acir_jitter
        self._rng = random.Random(random_seed)

        self._probing_event = threading.Event()
        self._lock = threading.Lock()
        self._was_probing = False
        self._use_ocv_outlier = False
        self._use_acir_outlier = False

    def set_probing(self, active: bool, ocv_outlier: bool = False, acir_outlier: bool = False) -> None:
        with self._lock:
            if active and not self._was_probing:
                self._use_ocv_outlier = ocv_outlier
                self._use_acir_outlier = acir_outlier
                self._was_probing = True
                self._probing_event.set()
            elif not active:
                self._was_probing = False
                self._probing_event.clear()

    def fetch_measurement(self) -> Optional[Tuple[float, float]]:
        if not self._probing_event.is_set():
            return None
        ocv_base = self.ocv_outlier if self._use_ocv_outlier else self.ocv_normal
        acir_base = self.acir_outlier if self._use_acir_outlier else self.acir_base
        ocv = ocv_base + self._rng.uniform(-self.ocv_jitter, self.ocv_jitter)
        acir = acir_base + self._rng.uniform(-self.acir_jitter, self.acir_jitter)
        return (acir, ocv)

    def initialize(self, sampling_rate: str = 'SLOW') -> None:
        pass

    def close(self) -> None:
        self._probing_event.clear()


def create_mock_device_for_gui(random_seed: Optional[int] = 1) -> InteractiveMockDevice:
    return InteractiveMockDevice(random_seed=random_seed)
