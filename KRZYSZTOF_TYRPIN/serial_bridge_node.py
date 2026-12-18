import math
import sys
import threading

import rclpy
import serial
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from std_msgs.msg import Float32


BAUDRATE = 115200
MAX_FRAME_BYTES = 128
MAX_READ_CHUNK_BYTES = 4096
FLOAT32_MAX = float.fromhex('0x1.fffffep127')


class FrameParser:

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._discarding_frame = False

    def feed(self, data: bytes) -> tuple[list[bytes], list[bytes]]:
        frames = []
        oversized_frames = []

        for byte in data:
            if self._discarding_frame:
                if byte == 0x0A:
                    self._discarding_frame = False
                continue

            if byte == 0x0A:
                frames.append(bytes(self._buffer))
                self._buffer.clear()
                continue

            if len(self._buffer) >= MAX_FRAME_BYTES:
                oversized_frames.append(bytes(self._buffer))
                self._buffer.clear()
                self._discarding_frame = True
                continue

            self._buffer.append(byte)

        return frames, oversized_frames


class SerialBridgeNode(Node):
    def __init__(self, port: str) -> None:
        super().__init__('drill_sensor_bridge')
        self._port = port
        self._latest: float | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._publisher = self.create_publisher(Float32, '/rover/drill/temperature', 10)
        self.create_timer(1.0, self._publish_temperature)
        self._reader = threading.Thread(target=self._read_uart, daemon=True)
        self._reader.start()

    def _read_uart(self) -> None:
        while not self._stop.is_set():
            try:
                with serial.Serial(self._port, BAUDRATE, timeout=0.2) as port:
                    parser = FrameParser()
                    while not self._stop.is_set():
                        size = min(port.in_waiting or 1, MAX_READ_CHUNK_BYTES)
                        frames, oversized = parser.feed(port.read(size))
                        for _ in oversized:
                            self.get_logger().warning('UART frame exceeds 128 bytes')
                        for frame in frames:
                            self._process_frame(frame)
            except OSError as error:
                if not self._stop.is_set():
                    self.get_logger().warning(f'UART error on {self._port}: {error}')
                    self._stop.wait(1.0)

    def _process_frame(self, frame: bytes) -> None:
        prefix = b'TEMP:'
        value = frame.removesuffix(b'\r')[len(prefix):]
        try:
            if not frame.startswith(prefix) or value != value.strip() or b'_' in value:
                raise ValueError
            temperature = float(value)
        except ValueError:
            self.get_logger().warning(f'Invalid UART frame: {frame!r}')
            return

        if not math.isfinite(temperature) or abs(temperature) > FLOAT32_MAX:
            self.get_logger().warning(f'Temperature outside Float32 range: {frame!r}')
            return

        with self._lock:
            self._latest = temperature

    def _publish_temperature(self) -> None:
        with self._lock:
            temperature = self._latest

        if temperature is not None:
            message = Float32()
            message.data = temperature
            self._publisher.publish(message)

    def destroy_node(self):
        self._stop.set()
        self._reader.join()
        return super().destroy_node()


def main() -> int:
    if len(sys.argv) < 2:
        print(f'Usage: python3 {sys.argv[0]} <serial_port_path>', file=sys.stderr)
        return 2

    rclpy.init()
    node = None
    try:
        node = SerialBridgeNode(sys.argv[1])
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if node is not None:
            node.destroy_node()
        rclpy.try_shutdown()

    return 0


if __name__ == '__main__':
    raise SystemExit(main())
