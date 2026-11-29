import pytest

from features.witsml_transmission.domain.models import ObjectType, bottom_up_delete_order


def test_hijos_antes_que_padres():
    orden = bottom_up_delete_order([ObjectType.WELL, ObjectType.LOG, ObjectType.WELLBORE])
    assert orden == [ObjectType.LOG, ObjectType.WELLBORE, ObjectType.WELL]


def test_acepta_nombres_wmls():
    orden = bottom_up_delete_order(["well", "mudLog", "trajectory"])
    assert orden == [ObjectType.MUDLOG, ObjectType.TRAJECTORY, ObjectType.WELL]


def test_tipo_desconocido_falla():
    with pytest.raises(ValueError):
        bottom_up_delete_order(["rig"])
