"""Element material offsets differ from flex object and connectivity offsets."""

from types import SimpleNamespace

import numpy as np
import pytest

from roboscenario.room_pbr import flex_material_groups


def test_rod_before_shell_does_not_hide_shell_material():
    model = SimpleNamespace(
        nflex=2,
        nflexelem=12,
        flex_elemnum=[8, 4],
        flex_elemadr=[0, 8],
        flex_matid=np.array([-1] * 8 + [3] * 4),
    )
    groups = flex_material_groups(model, 1)
    assert len(groups) == 1 and groups[0][0] == 3
    np.testing.assert_array_equal(groups[0][1], [0, 1, 2, 3])


def test_each_material_keeps_original_local_element_indices():
    model = SimpleNamespace(
        nflex=2,
        nflexelem=8,
        flex_elemnum=[2, 6],
        flex_elemadr=[0, 2],
        flex_matid=np.array([4, 4, 7, 2, 7, 2, 2, 7]),
    )
    groups = flex_material_groups(model, 1)
    assert [g[0] for g in groups] == [2, 7]
    np.testing.assert_array_equal(groups[0][1], [1, 3, 4])
    np.testing.assert_array_equal(groups[1][1], [0, 2, 5])


def test_legacy_per_flex_materials_remain_supported():
    model = SimpleNamespace(
        nflex=2, nflexelem=8, flex_elemnum=[2, 6], flex_elemadr=[0, 2], flex_matid=np.array([4, 7])
    )
    groups = flex_material_groups(model, 1)
    assert groups[0][0] == 7
    np.testing.assert_array_equal(groups[0][1], np.arange(6))


def test_unknown_layout_fails_explicitly():
    model = SimpleNamespace(
        nflex=2,
        nflexelem=8,
        flex_elemnum=[2, 6],
        flex_elemadr=[0, 2],
        flex_matid=np.array([4, 7, 8]),
    )
    with pytest.raises(ValueError, match="material layout"):
        flex_material_groups(model, 1)
