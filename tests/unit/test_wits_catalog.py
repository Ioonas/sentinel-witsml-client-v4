from features.channel_mapping.domain.catalog import (
    EXTENSIONS, SERVICE_PROFILES, WITS0_CATALOG, WITS_CHANNELS, describe_code, source_unit,
)
from features.channel_mapping.domain.conversion import conversion
from features.witsml_transmission.domain import units


def test_standard_catalog_has_all_25_records_without_spares():
    records = {c.record for c in WITS_CHANNELS.values()}
    assert records == set(range(1, 26))
    assert sum(1 for c in WITS_CHANNELS.values() if not c.spare) == 892
    assert "0141" not in WITS0_CATALOG or not WITS_CHANNELS["0141"].spare or "0141" in EXTENSIONS


def test_conflicting_codes_follow_the_standard():
    assert WITS0_CATALOG["0119"][0] == "TQX"          # antes TIME
    assert WITS0_CATALOG["0208"][0] == "DMEA"         # antes SPM1
    assert WITS0_CATALOG["0109"][0] == "DBTV"         # antes DMCK
    assert WITS0_CATALOG["0720"][0] == "SDLS"         # antes SOLS
    assert WITS0_CATALOG["0115"][:2] == ("HKLX", "kN")
    assert "Carga en el gancho" in WITS0_CATALOG["0115"][2]


def test_kilodecanewton_arrives_as_kdan_and_is_sent_in_kn():
    assert WITS_CHANNELS["0114"].wits_metric == "KDN"
    assert source_unit("0114") == "kdaN" and WITS0_CATALOG["0114"][1] == "kN"
    assert conversion("kdaN", "kN") == (10.0, 0.0)


def test_extensions_are_kept_and_marked_as_non_standard():
    assert EXTENSIONS["0199"].mnemonic == "TIME" and "extensión" in describe_code("0199").lower()
    assert EXTENSIONS["0156"].mnemonic == "PLP"                         # MPD
    assert "SPR1" in describe_code("0141") and EXTENSIONS["0141"].mnemonic == "TRM"  # canal de reserva usado
    assert WITS0_CATALOG["0156"][0] == "PLP"


def test_every_catalog_unit_is_valid_witsml():
    bad = {u for _, u, _ in WITS0_CATALOG.values() if u and not units.is_valid(u)}
    assert bad == set()


def test_templates_agree_with_the_standard_or_are_declared_extensions():
    allowed_redefinitions = {"0115", "0138", "0139", "0140", "1210"}  # ver _REDEFINED
    for name, items in SERVICE_PROFILES.items():
        for code, mnemonic, unit, _ in items:
            std = WITS_CHANNELS.get(code)
            if std is None or std.spare or code in allowed_redefinitions:
                assert code in EXTENSIONS, f"{name}: {code} {mnemonic} no es estándar ni extensión declarada"
            else:
                assert mnemonic.startswith(std.mnemonic), f"{name}: {code} {mnemonic} ≠ {std.mnemonic}"


def test_redefined_codes_warn_in_the_tooltip():
    text = describe_code("0115")
    assert "HKLX" in text and "ROP" in text and "redefine" in text
