"""Carry two independent mugs into the same sink without resetting the arm."""

import numpy as np
import roboassets as ra
from roboassets.solids import body_frame

from . import DT
from .loading import open_hinge
from .outcomes import _clear, _first
from .transfers import TransferPlan, _park, _point


class ClearSink(TransferPlan):
    def _sink(self, places):
        sink = places["sink"]
        sink = open_hinge(places, sink, "spout", "sink_spout")
        places[sink.name] = sink
        self.receiver = self.pad = sink
        self.floor = -0.003 if self.rolling else 0.0
        self.torso, self.height = 0.115, 0.119
        for name in ("wash_sink_0", "wash_sink_1", "porcelain_demitasse", "cortado_mug"):
            places.pop(name, None)
        _park(places, sink, (0, -0.655))
        self.offset[2] = 0.036
        self.item = "porcelain_demitasse"
        self.asset = ra.load(self.item, fidelity="L1")
        self.side = 1 if self.seed % 2 else -1
        x = self.side * (0.095, 0.16, 0.20)[self.seed % 3]
        self.landing = _point(sink, (-self.side * 0.185, -0.052, 0.6944))
        return sink, _point(sink, (x, -0.255, 0.90))

    def __init__(self, seed, room, target, design, *, rolling=False):
        # A compliant, motor-held torso can leave the first foot just
        # above the basin. Lower the wrist target, keeping the actual
        # landing point and the measured support requirement unchanged.
        self.rolling = rolling
        super().__init__(seed, room, target, design, "put_mug_in_sink")
        self.floor = 0.0
        base, sink, first = self.contacts
        self.instruction = "Place the demitasse in the sink, then put the cortado mug beside it."
        # A raised dishwasher can border the side rim. Use opposite ends
        # of the broad front ledge to leave room for the descending wrist.
        x, y = (0.205, -0.255) if rolling else (0.34, -0.18)
        second = ra.Place(
            "cortado_mug",
            ra.load("cortado_mug", fidelity="L1"),
            tuple(_point(sink, (-self.side * x, y, 0.9))),
            base.yaw,
        )
        self.places = (*self.places, second)
        self.items = self.bodies = (first.name, second.name)
        self.goals = self.landing, _point(sink, (self.side * 0.185, -0.038, 0.6944))
        path, moves = self.path, self.moves
        self.offset[2] = 0.053
        self.landing = self.goals[1]
        self._route(second.center, base)
        self.landing = self.goals[0]
        end = len(path)
        self.path = np.vstack([path, self.path])
        self.moves = moves + [(end, 450, False)] + [(i + end, n, g) for i, n, g in self.moves]
        self.steps = sum(n for _, n, _ in self.moves)
        session = self.arm.connect(
            [base, sink, first, second],
            pose=dict(zip(self.model.joint_names, self.start, strict=True)),
            dt=DT,
            center_column=True,
        )
        self.world, self.contact_parts = session.world, session.contact_parts
        self.initial = self.world.state_dict()

    def score(self, data):
        events = {}
        ticks = []
        errors = []

        def result(failure):
            return dict(
                passed=failure is None,
                failure=failure,
                step_ticks=ticks + [None] * (4 - len(ticks)),
                events=events,
                destination="sink",
                placement_errors_m=errors,
            )

        if np.any(data["effort"][:, self.locked]) or not np.allclose(
            data["q"][:, self.locked], self.start[self.locked], atol=1e-7, rtol=0
        ):
            return result("base_or_torso_moved")
        for i, name in enumerate(self.items):
            mug = next(p for p in self.places if p.name == name)
            rotation = data["rotation"][:, i]
            inv = np.linalg.inv(body_frame(mug.asset)[0])
            root = data["position"][:, i] + rotation @ inv[:3, 3]
            support = data["support_n"][:, i] > 0.1
            jaw = data["jaw_n"][:, i]
            held = (jaw > 0.2).all(axis=1)
            free = (jaw < 0.05).all(axis=1)
            start = ticks[-1] + 1 if ticks else 0
            grasp = _first(held & support, after=start)
            if (
                grasp is None
                or not free[:start].all()
                or np.linalg.norm(root[:grasp] - root[0], axis=1).max() > 0.005
            ):
                return result("invalid_pickup_" + name)
            lift = _first(held & ~support & (root[:, 2] >= root[0, 2] + 0.08), after=grasp)
            events["lift_" + name] = lift
            if lift is None:
                return result("no_lift_" + name)
            ticks.append(lift)
            delta = root - self.goals[i]
            error = np.linalg.norm(delta[:, :2], axis=1)
            errors.append(float(error[-1]))
            loss = np.flatnonzero(~held[grasp:])
            if not len(loss):
                return result("still_held_" + name)
            release = grasp + loss[0]
            # A mug can touch the basin with one edge of its foot first.
            # Check actual upward support before opening and flat seating after.
            if (
                release <= lift
                or not support[release - 5 : release].all()
                or abs(delta[release, 2]) > 0.01
                or error[release] > 0.025
            ):
                return result("dropped_" + name)
            stable = (
                free
                & support
                & (error < 0.025)
                & (abs(delta[:, 2]) < 0.002)
                & ((rotation @ inv[:3, 2])[:, 2] > 0.98)
                & (np.linalg.norm(data["velocity"][:, i], axis=1) < 0.01)
            )
            place = _first(stable, after=release)
            events["place_" + name] = place
            if place is None or not stable[place:].all():
                return result("displaced_" + name)
            ticks.append(place)
        if (data["contact_n"] > 0.1).any():
            return result("jaw_hit_fixture")
        if not _clear(self, data, moving=self.bodies):
            return result("scenery_overlap")
        return result(None)
