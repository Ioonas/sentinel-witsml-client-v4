"""Hallazgo 15 de la auditoría: la lista de fuentes de tiempo y la visibilidad del índice viven en un solo lugar."""
from features.channel_mapping.domain.mapping import TIME_SOURCE_CHOICES, TimeSource, index_visibility


def test_time_source_choices_cover_every_source_once():
    values = [v for v, _ in TIME_SOURCE_CHOICES]
    assert sorted(values, key=lambda v: v.value) == sorted(TimeSource, key=lambda v: v.value)


def test_depth_index_shows_only_unit_and_hides_time_fields():
    vis = index_visibility(False, TimeSource.CLOCK)
    assert vis["unit"] and not vis["time_source"] and not vis["date_code"]


def test_clock_time_index_hides_code_and_date_fields():
    vis = index_visibility(True, TimeSource.CLOCK)
    assert vis["time_source"] and not vis["index_code"] and not vis["date_code"] and not vis["unit"]


def test_date_time_codes_show_date_fields():
    vis = index_visibility(True, TimeSource.DATE_TIME_CODES)
    assert vis["index_code"] and vis["date_code"] and vis["date_time_zone"]
