from features.channel_mapping.domain.unit_check import mismatch_message, unit_mismatches


def test_reads_the_datastore_452_message():
    msg = "WMLS_UpdateInStore(log) falló con código -452: unidad de 'SPPA' en unitList ('Pa') no coincide con logCurveInfo ('psi')"
    assert unit_mismatches(msg) == [("SPPA", "Pa", "psi")]


def test_round_trips_its_own_message_with_several_curves():
    msg = mismatch_message("L", [("SPPA", "Pa", "psi"), ("MTOA", "degC", "degF")])
    assert "SPPA" in msg and "psi" in msg
    assert unit_mismatches(msg) == [("SPPA", "Pa", "psi"), ("MTOA", "degC", "degF")]


def test_nothing_to_read():
    assert unit_mismatches("") == [] and unit_mismatches("otra cosa") == []
