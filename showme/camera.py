"""The overhead camera: the simulator's top camera, or a real camera through RUA.

    camera = OverheadCamera.from_name("sim")      # http://127.0.0.1:8800/frame/top.jpg
    camera = OverheadCamera.from_name("table")    # RUA camera started with --camera table=0
    jpeg = await camera.jpeg()
"""

import asyncio
import io
import urllib.request

import numpy as np
from PIL import Image

SIM_URL = "http://127.0.0.1:8800/frame/top.jpg"


class OverheadCamera:
    def __init__(self, name: str, station=None) -> None:
        self.name = name
        self.station = station  # a StationClient, for real cameras

    @classmethod
    def from_name(cls, name: str, station=None) -> "OverheadCamera":
        if name != "sim" and station is None:
            raise ValueError("A real camera is read through the RUA station: pass the StationClient")
        return cls(name, station)

    async def jpeg(self) -> bytes:
        if self.name == "sim":
            return await asyncio.to_thread(lambda: urllib.request.urlopen(SIM_URL, timeout=10).read())
        return (await self.station.camera_jpeg(self.name)).jpeg

    async def rgb(self) -> np.ndarray:
        return np.array(Image.open(io.BytesIO(await self.jpeg())).convert("RGB"))
