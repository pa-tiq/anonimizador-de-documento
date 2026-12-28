"""Testes iniciais (smoke) da Fase 0."""

from __future__ import annotations

import pytest

from anonimizador import __version__
from anonimizador.config.settings import AppSettings


@pytest.mark.unit
def test_version_and_settings() -> None:
    assert __version__ == "0.1.0"
    settings = AppSettings()
    assert settings.app_name == "Anonimizador de Documentos"
    assert settings.ocr_dpi == 300
    assert settings.export_flatten_dpi == 200


@pytest.mark.ui
def test_main_window_instantiates(qtbot: object) -> None:
    from anonimizador.ui.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)  # type: ignore[attr-defined]
    assert window.windowTitle() == "Anonimizador de Documentos"
