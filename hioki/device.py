import serial
import time
import logging
from typing import Protocol


class Device(Protocol):
    """Protocol for Hioki device-like objects used by run_measurement."""
    def initialize(self, sampling_rate: str = 'SLOW') -> None: ...
    def fetch_measurement(self) -> tuple[float, float] | None: ...
    def close(self) -> None: ...


class HiokiDevice:

    def __init__(self, port: str, baud_rate: int):
        self.ser = serial.Serial(port, baud_rate, timeout=1)

    def send_command(self, command: str) -> str:
        self.ser.write((command + '\r\n').encode())
        try:
            return self.ser.read_until(b'\n').decode().strip()
        except serial.SerialTimeoutException:
            return ""

    def initialize(self, sampling_rate: str = 'SLOW'):
        self.send_command('*RST')
        self.send_command(f':SAMP:RATE {sampling_rate}')
        self.send_command(':RES:RANG 300E-3') # 300mΩ range
        self.send_command(':VOLT:RANG 6')     # 6V range
        time.sleep(0.5)

    def fetch_measurement(self) -> tuple[float, float] | None:
        data = self.send_command(':FETC?')
        if data and ',' in data:
            try:
                acir, ocv = map(float, data.split(','))

                # Reject error values (+/- 1e6, 1e7, 1e8, 1e9 and +1e10) (from Hioki manual)
                if abs(acir) >= 1.0e6 or abs(ocv) >= 1.0e6:
                    return None

                return acir * 1000, ocv # *1000 to convert Ω to mΩ
            except ValueError:
                return None
        return None

    def close(self):
        try:
            self.ser.write(b'*RST\r\n')
        except Exception as e:
            logging.warning(f"Failed to send reset command during close: {e}")
        finally:
            try:
                self.ser.close()
            except Exception as e:
                logging.error(f"Failed to close serial port: {e}")
