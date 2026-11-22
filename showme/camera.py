"""The overhead camera: the simulator's top camera, a real camera through RUA, or a USB
camera read directly (no RUA station needed, so it works without the arm).

    camera = OverheadCamera.from_name("sim")      # http://127.0.0.1:8800/frame/top.jpg
    camera = OverheadCamera.from_name("table")    # RUA camera started with --camera table=0
    camera = OverheadCamera.from_name("usb:1")    # USB camera 1, straight through OpenCV
    jpeg = await camera.jpeg()

On a Mac the built-in camera is usually usb:0, so a plugged-in webcam is usually usb:1.
"""

import asyncio
import io
import urllib.request

import numpy as np
from PIL import Image

SIM_URL = "http://127.0.0.1:8800/frame/top.jpg"
USB_SIZE = (1920, 1080)  # asked for; the camera may give less
USB_WARMUP_FRAMES = 10   # the first frames after opening are dark while auto-exposure settles
USB_FLUSH_FRAMES = 3     # frames queued since the last photo are stale


class OverheadCamera:
    def __init__(self, name: str, station=None) -> None:
        self.name = name
        self.station = station  # a StationClient, for real cameras read through RUA
        self._capture = None    # an open cv2.VideoCapture, for usb:N

    @classmethod
    def from_name(cls, name: str, station=None) -> "OverheadCamera":
        if name.startswith("usb:"):
            if not name[4:].isdigit():
                raise ValueError(f"'{name}': a USB camera is usb: and a number, like usb:1")
            return cls(name)
        if name != "sim" and station is None:
            raise ValueError("A real camera is read through the RUA station: pass the StationClient")
        return cls(name, station)

    async def jpeg(self) -> bytes:
        if self.name == "sim":
            return await asyncio.to_thread(lambda: urllib.request.urlopen(SIM_URL, timeout=10).read())
        if self.name.startswith("usb:"):
            return await asyncio.to_thread(self._usb_jpeg)
        return (await self.station.camera_jpeg(self.name)).jpeg

    def _usb_jpeg(self) -> bytes:
        import cv2

        if self._capture is None:
            index = int(self.name[4:])
            capture = cv2.VideoCapture(index)
            if not capture.isOpened():
                raise SystemExit(
                    f"No camera at usb:{index}. Try usb:0 or usb:2. On a Mac, allow camera access for your "
                    "terminal app in System Settings > Privacy & Security > Camera, then open a new terminal.")
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, USB_SIZE[0])
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, USB_SIZE[1])
            for _ in range(USB_WARMUP_FRAMES):
                capture.read()
            self._capture = capture
        for _ in range(USB_FLUSH_FRAMES):
            self._capture.grab()
        ok, frame = self._capture.read()
        if not ok:
            raise SystemExit(f"{self.name} opened but gave no picture. Is another app using the camera?")
        ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 92])
        return encoded.tobytes()

    def close(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None

    async def rgb(self) -> np.ndarray:
        return np.array(Image.open(io.BytesIO(await self.jpeg())).convert("RGB"))
