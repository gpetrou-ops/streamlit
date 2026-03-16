import statistics


class MeasurementProcessor:

    def __init__(self, threshold: int, voltage_tolerance: float, resistance_tolerance: float):
        self.threshold = threshold
        self.voltage_tolerance = voltage_tolerance
        self.resistance_tolerance = resistance_tolerance

    def find_largest_cluster(self, values: list[float], tolerance: float) -> tuple[int, list[float]]:
        if len(values) < self.threshold:
            return 0, []

        sorted_vals = sorted(values)
        left = 0
        max_size = 0
        cluster = []

        for right in range(len(sorted_vals)):
            while sorted_vals[right] - sorted_vals[left] > tolerance:
                left += 1
            current_size = right - left + 1
            if current_size >= self.threshold and current_size > max_size:
                max_size = current_size
                cluster = sorted_vals[left:right+1]

        return max_size, cluster

    def validate_and_compute(self, ocv_all: list[float], acir_all: list[float]) -> tuple[float, float] | None:
        """Returns (ocv, acir) or None."""
        ocv_size, ocv_cluster = self.find_largest_cluster(ocv_all, self.voltage_tolerance)
        acir_size, acir_cluster = self.find_largest_cluster(acir_all, self.resistance_tolerance)

        if ocv_size >= self.threshold and acir_size >= self.threshold:
            return statistics.median(ocv_cluster), statistics.median(acir_cluster)
        return None
