"""A finite native inlet that stops before an emitter can recycle live water."""

import math


class FiniteLiquidInlet:
    """Leave allocation and initial particle state to the native emitter.

    Genesis 1.5 emitters normally recycle their particle buffer. The inlet
    reserves enough unused slots for two worst-case batches and stops instead.
    It never resets the cursor or edits any emitted particle's position.
    """

    def __init__(self, emitter, *, diameter, particle_size, dt, max_speed):
        values = (diameter, particle_size, dt, max_speed)
        if not all(math.isfinite(v) and v > 0 for v in values):
            raise ValueError("Declare finite positive inlet dimensions and timing")
        if int(emitter._next_particle) != 0:
            raise ValueError("A finite inlet needs a fresh native emitter buffer")
        self.emitter = emitter
        self.diameter, self.max_speed = diameter, max_speed
        self.used_particles = 0
        self.exhausted = False
        # A circular cross section fits inside this square. Accumulation can
        # retain less than one particle spacing from earlier short segments.
        width = math.ceil(diameter / particle_size) + 2
        layers = math.ceil(max_speed * dt / particle_size) + 2
        self.batch_bound = width * width * layers
        self.capacity = int(emitter._max_particles)
        if self.capacity <= 2 * self.batch_bound:
            raise ValueError("Emitter capacity must include a reserve beyond two batches")

    def emit(self, *, speed, position, direction):
        if not math.isfinite(speed) or not 0 <= speed <= self.max_speed:
            raise ValueError("Choose a speed within the declared native inlet range")
        if (
            len(position) != 3
            or len(direction) != 3
            or not all(math.isfinite(v) for v in (*position, *direction))
            or sum(v * v for v in direction) <= 0
        ):
            raise ValueError("Choose a finite inlet frame and nonzero direction")
        if speed == 0 or self.exhausted:
            return 0
        if self.used_particles + 2 * self.batch_bound >= self.capacity:
            self.exhausted = True
            return 0
        if int(self.emitter._next_particle) != self.used_particles:
            raise RuntimeError("Native inlet cursor changed outside the finite source")
        self.emitter.emit(
            droplet_shape="circle",
            droplet_size=self.diameter,
            pos=position,
            direction=direction,
            speed=speed,
        )
        current = int(self.emitter._next_particle)
        produced = current - self.used_particles
        if not 0 <= produced <= self.batch_bound:
            self.exhausted = True
            raise RuntimeError("Native emitter exceeded its bounded allocation contract")
        self.used_particles = current
        return produced
