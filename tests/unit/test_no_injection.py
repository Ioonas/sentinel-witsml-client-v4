"""La inyección de tramas de prueba se retiró: no debe quedar código, botón ni texto que la invoque."""
from pathlib import Path

from features.wits0_ingestion.application.pipeline import Pipeline
from features.wits0_ingestion.presentation.controller import Wits0Controller

ROOT = Path(__file__).resolve().parents[2]
SOURCES = [ROOT / "features/wits0_ingestion/presentation/sources_panel.py",
           ROOT / "features/wits0_ingestion/presentation/controller.py",
           ROOT / "features/wits0_ingestion/application/pipeline.py"]


def test_pipeline_has_no_inject():
    assert not hasattr(Pipeline, "inject")


def test_controller_has_no_inject_test_frame():
    assert not hasattr(Wits0Controller, "inject_test_frame")


def test_no_injection_text_or_button_in_sources():
    for path in SOURCES:
        text = path.read_text(encoding="utf-8")
        assert "Inyectar" not in text, path
        assert "inject_btn" not in text, path
        assert "[prueba]" not in text, path
