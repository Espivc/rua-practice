"""Robot skills on top of the RUA SDK: park, hover, pick_at, drop_at.

Everything goes through Hebbian's StationClient: the station plans every move, checks
joint limits and self-collision, and stops on faults. Positions are table positions
in metres from table.json's frame; heights come from table.json too.

    async with Robot.connect("pick test") as robot:
        await robot.pick_at(0.21, 0.04)
        await robot.drop_at(0.18, -0.08)
        await robot.park()
"""

import asyncio
import time
from contextlib import asynccontextmanager

from hebbian_rua import StationClient
from hebbian_rua.client.contract.station_api import ArmMode, GraspOrientation, PreviewRefused
from hebbian_rua.client.station_types import LeaseHeldElsewhere

from showme.table import in_safe_box, load_table

ARM = "follower"
STATION = "http://127.0.0.1:8792"
PARK = [1.7, -1.6, 1.3, 1.4, 0.0]  # turned to the side, off the mat and out of the overhead view
YAWS = [90, -90, 0, 180, 45, -45, 135, -135]  # jaw twists to try, in degrees
LEASE_WAIT_S = 30  # how long to wait for another program to let go of the arm
TRAVEL_SPEED, SLOW_SPEED = 1.5, 0.8  # rad/s
OPEN, CLOSED = 1.0, 0.0


class SkillError(RuntimeError):
    """A move did not get where it should; the message says which and why."""


def jaw_direction(quaternion: list[float]) -> tuple[float, float]:
    """Horizontal unit vector from the fixed jaw toward the moving jaw, for a tool turned by
    `quaternion` (RUA order: x, y, z, w). The moving jaw closes along the tool's -x axis."""
    qx, qy, qz, qw = quaternion
    # first column of the rotation matrix = the tool's +x axis in the world
    ax = 1 - 2 * (qy * qy + qz * qz)
    ay = 2 * (qx * qy + qz * qw)
    n = (ax * ax + ay * ay) ** 0.5 or 1.0
    return -ax / n, -ay / n


class Robot:
    def __init__(self, station: StationClient, lease) -> None:
        self.station = station
        self.lease = lease
        self.arm = station.arm(ARM)  # reads, previews, enable
        self.move = lease.arm(ARM)  # motion needs the lease
        self.table = load_table()
        self._yaw_cache: dict[tuple[float, float], GraspOrientation] = {}

    @classmethod
    @asynccontextmanager
    async def connect(cls, task: str = "show me once", server: str = STATION):
        async with StationClient(server) as station:
            arm = station.arm(ARM)
            # A program that just stopped can hold the arm for a few more seconds (until its
            # lease runs out), so wait for it rather than failing straight away.
            deadline = time.monotonic() + LEASE_WAIT_S
            while True:
                try:
                    holding = station.holding_lease(task)
                    lease = await holding.__aenter__()
                    break
                except LeaseHeldElsewhere as error:
                    if time.monotonic() > deadline:
                        raise SystemExit(
                            f"{error}. Only one program can move the arm at a time: stop the other "
                            "one with Ctrl+C in its terminal tab, then try again."
                        ) from None
                    print("waiting for the other program to let go of the arm...", flush=True)
                    await asyncio.sleep(2)
            try:
                if (await arm.state()).mode != ArmMode.holding:
                    enabled = await arm.enable()
                    if not enabled.completed:
                        raise SkillError(f"Could not enable the arm: {enabled.outcome.value} {enabled.detail}")
                yield cls(station, lease)
            finally:
                await holding.__aexit__(None, None, None)

    async def _check(self, result, what: str) -> None:
        if not result.completed or result.was_limited:
            raise SkillError(f"{what}: {result.outcome.value} {result.detail or ''}".strip())

    async def down_orientation(self, x: float, y: float) -> GraspOrientation:
        """A jaw twist that reaches (x, y) pointing straight down, at both hover and grasp height."""
        key = (round(x, 3), round(y, 3))
        if key in self._yaw_cache:
            return self._yaw_cache[key]
        heights = (self.table["hover_height"], self.table["grasp_height"])
        for yaw in YAWS:
            o = GraspOrientation(approach="down", jaw_yaw_degrees=yaw)
            reachable = True
            for z in heights:
                p = await self.arm.preview_pose([x, y, z], o)
                if isinstance(p, PreviewRefused) or not getattr(p.outcome, "within_tolerance", False):
                    reachable = False
                    break
            if reachable:
                self._yaw_cache[key] = o
                return o
        raise SkillError(f"({x:.3f}, {y:.3f}) can't be reached pointing straight down")

    def _guard(self, x: float, y: float) -> None:
        if not in_safe_box(x, y, self.table):
            box = self.table["safe_box"]
            raise SkillError(f"({x:.3f}, {y:.3f}) is outside the safe box x {box['x']} y {box['y']}")

    async def park(self) -> None:
        """Move off the mat so the overhead camera sees everything."""
        await self._check(await self.move.move_to_joints(PARK, max_joint_speed=TRAVEL_SPEED), "park")

    async def grasp_pose(self, x: float, y: float) -> tuple[float, float, GraspOrientation]:
        """Where the tool must go, and how it is turned, so that the MIDDLE of the jaws is over
        (x, y) pointing straight down.

        RUA's tool point is the inner face of the fixed jaw, and the moving jaw closes toward
        it (gripper link +x, which is the tool's -x). Putting the tool point on a part's centre
        would drive the fixed jaw into the part, so the tool goes grasp_offset to the fixed-jaw
        side. Which way that is depends on the jaw twist, so it is read from RUA's own preview."""
        d = self.table["grasp_offset"]
        z = self.table["table_z"] + self.table["grasp_height"]
        tx, ty = x, y
        for _ in range(4):
            o = await self.down_orientation(tx, ty)
            p = await self.arm.preview_pose([tx, ty, z], o)
            dx, dy = jaw_direction(p.outcome.pose.quaternion)
            nx, ny = x - d * dx, y - d * dy
            if abs(nx - tx) < 2e-4 and abs(ny - ty) < 2e-4:
                return round(tx, 4), round(ty, 4), o
            tx, ty = nx, ny
        raise SkillError(f"no steady way to put the jaws around ({x:.3f}, {y:.3f})")

    async def hover(self, x: float, y: float, height: float | None = None) -> None:
        """Hover with the middle of the jaws over (x, y)."""
        self._guard(x, y)
        tx, ty, o = await self.grasp_pose(x, y)
        z = self.table["table_z"] + (height if height is not None else self.table["hover_height"])
        await self._check(await self.move.move_to_pose([tx, ty, z], o, max_joint_speed=TRAVEL_SPEED),
                          f"hover over ({x:.3f}, {y:.3f})")

    async def pick_at(self, x: float, y: float) -> None:
        """Open just enough, hover with the jaws around (x, y), lower, close, lift.

        Raises SkillError if the jaws closed on nothing (after reopening and lifting)."""
        self._guard(x, y)
        tx, ty, o = await self.grasp_pose(x, y)
        grasp_z = self.table["table_z"] + self.table["grasp_height"]
        await self._check(await self.move.set_gripper(self.table["grasp_opening"]), "open gripper")
        await self.hover(x, y)
        await self._check(await self.move.move_to_pose([tx, ty, grasp_z], o, max_joint_speed=SLOW_SPEED),
                          "lower to grasp")
        closed = await self.move.set_gripper(CLOSED)  # stops on contact: "completed" either way
        if not closed.completed:
            raise SkillError(f"close gripper: {closed.outcome.value} {closed.detail or ''}")
        # Grip check: jaws that closed all the way hold nothing; an object stops them part-way.
        opening = (await self.arm.state()).gripper_opening
        if opening is not None and opening < self.table["grip_empty_below"]:
            await self._check(await self.move.set_gripper(self.table["grasp_opening"]), "open gripper")
            await self.hover(x, y)
            raise SkillError(f"missed: nothing in the gripper (it closed to {opening:.2f})")
        await self.hover(x, y)

    async def drop_at(self, x: float, y: float) -> None:
        """Carry the held object so its centre is over (x, y), and open."""
        await self.hover(x, y, self.table["drop_height"])
        await self._check(await self.move.set_gripper(self.table["grasp_opening"]), "open gripper")
        await self.hover(x, y)

    async def set_gripper(self, opening: float) -> None:
        await self._check(await self.move.set_gripper(opening), "gripper")
