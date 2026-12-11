"""A long-running inlet must retain old water instead of recycling its slots."""

import pytest

from roboscenario.finite_liquid_inlet import FiniteLiquidInlet


class NativeBuffer:
    def __init__(self):
        self._next_particle = 0
        self._max_particles = 2000
        self.calls = 0
        self.overwritten_live_slots = 0

    def emit(self, **kwargs):
        count = 50
        if self._next_particle == 0 and self.calls:
            self.overwritten_live_slots += count
        self.calls += 1
        self._next_particle += count
        if self._next_particle + count > self._max_particles:
            self._next_particle = 0


def inlet(native):
    return FiniteLiquidInlet(native, diameter=0.028, particle_size=0.004, dt=0.01, max_speed=0.12)


def test_long_flow_exhausts_without_overwriting_emitted_water():
    native = NativeBuffer()
    source = inlet(native)
    total = sum(
        source.emit(speed=0.1, position=[0, 0, 1], direction=[0, 0, -1]) for _ in range(500)
    )
    assert source.exhausted and 0 < total < native._max_particles
    assert total == source.used_particles == native._next_particle
    assert native.overwritten_live_slots == 0


def test_closing_the_inlet_does_not_modify_native_particles():
    native = NativeBuffer()
    source = inlet(native)
    source.emit(speed=0.1, position=[0, 0, 1], direction=[0, 0, -1])
    before = native._next_particle, native.calls
    for _ in range(100):
        assert source.emit(speed=0, position=[0, 0, 1], direction=[0, 0, -1]) == 0
    assert (native._next_particle, native.calls) == before


def test_external_native_cursor_change_is_rejected():
    native = NativeBuffer()
    source = inlet(native)
    native._next_particle = 12
    with pytest.raises(RuntimeError, match="cursor changed"):
        source.emit(speed=0.1, position=[0, 0, 1], direction=[0, 0, -1])
