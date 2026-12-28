"""Arrastrar archivos a la ventana: cada extensión llega al importador que ya existe."""
from ui.drop_routes import ACCEPTED_TEXT, PROFILES, SURVEY, candidates


def test_profile_files_go_to_the_mapping_importer():
    assert candidates("perfiles.json") == (PROFILES,)
    assert candidates("cliente_anterior.db") == (PROFILES,)


def test_survey_files_go_to_the_trajectory_importer():
    assert candidates("encuesta.xlsx") == (SURVEY,)
    assert candidates("encuesta.XML") == (SURVEY,)


def test_csv_is_tried_as_profiles_first_then_as_survey():
    assert candidates("datos.csv") == (PROFILES, SURVEY)


def test_unsupported_files_have_no_route():
    assert candidates("tarjeta.xsd") == ()
    assert candidates("grabacion.wits") == ()


def test_the_accepted_formats_are_named_in_the_message():
    assert ".json" in ACCEPTED_TEXT and ".xlsx" in ACCEPTED_TEXT
