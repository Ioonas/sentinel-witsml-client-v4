"""Comparación de estrategias para códigos WITS0 repetidos dentro de una trama.

Estrategias:
  A) rechazar la trama completa
  B) conservar el último valor, en silencio (comportamiento actual del cliente viejo)
  C) conservar el primer valor y avisar
  D) descartar solo el código repetido y avisar
Cada prueba fija una propiedad medible, para decidir con datos.
"""
import pytest

from migracion.prototipos.wits0_strategies import (
    ESTRATEGIAS, contar_codigos, aplicar,
)

TRAMA_LIMPIA = "&&\n0108 12.5\n0110 3\n0113 1\n0119 1\n0121 80.2\n0140 4.1\n!!"
TRAMA_DUPLICADA = "&&\n0108 12.5\n0110 3\n0110 7\n0113 1\n0119 1\n0121 80.2\n0140 4.1\n!!"


def test_trama_limpia_es_igual_en_todas_las_estrategias():
    base = aplicar("rechazar", TRAMA_LIMPIA)
    for estrategia in ESTRATEGIAS:
        res = aplicar(estrategia, TRAMA_LIMPIA)
        assert res.datos == base.datos and res.avisos == []


def test_rechazar_pierde_todos_los_canales_de_la_trama():
    res = aplicar("rechazar", TRAMA_DUPLICADA)
    assert res.datos is None
    assert res.avisos  # queda rastro


def test_ultimo_gana_en_silencio_deja_un_valor_sin_aviso():
    res = aplicar("ultimo_silencioso", TRAMA_DUPLICADA)
    assert res.datos["0110"] == "7"
    assert res.avisos == []  # el operador no se entera


def test_primero_con_aviso_conserva_un_valor_pero_lo_marca():
    res = aplicar("primero_con_aviso", TRAMA_DUPLICADA)
    assert res.datos["0110"] == "3"
    assert any("0110" in a for a in res.avisos)


def test_descartar_codigo_conserva_el_resto_y_avisa():
    res = aplicar("descartar_codigo", TRAMA_DUPLICADA)
    assert "0110" not in res.datos
    assert res.datos["0108"] == "12.5" and res.datos["0121"] == "80.2"
    assert any("0110" in a for a in res.avisos)


def test_comportamiento_actual_entrega_valor_ambiguo_sin_aviso():
    # Documenta el defecto del cliente viejo: es el caso que la fase 4 corrige.
    res = aplicar("ultimo_silencioso", TRAMA_DUPLICADA)
    assert res.datos["0110"] == "7" and res.avisos == []


@pytest.mark.parametrize("estrategia", [e for e in ESTRATEGIAS if e != "ultimo_silencioso"])
def test_propuestas_no_entregan_valor_ambiguo_sin_aviso(estrategia):
    res = aplicar(estrategia, TRAMA_DUPLICADA)
    if res.datos and "0110" in res.datos:
        assert res.avisos


def test_tabla_de_compromiso(capsys):
    total = len(contar_codigos(TRAMA_DUPLICADA))  # códigos únicos
    print("\nestrategia           canales_conservados  valor_0110  aviso")
    for estrategia in ESTRATEGIAS:
        res = aplicar(estrategia, TRAMA_DUPLICADA)
        n = 0 if res.datos is None else len(res.datos)
        v = "-" if not res.datos or "0110" not in res.datos else res.datos["0110"]
        print(f"{estrategia:<20} {n}/{total:<18} {v:<11} {'sí' if res.avisos else 'no'}")
    assert total == 6
