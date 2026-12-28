"""Inicialização de logging higienizado e criação da aplicação PySide6."""

from __future__ import annotations

import logging
from collections.abc import Sequence

from anonimizador import __version__
from anonimizador.config.settings import AppSettings


def configure_logging(level: str = "INFO") -> None:
    """Configura logging técnico sem registrar conteúdo de documentos."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        level=numeric_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        force=False,
    )


def run_app(argv: Sequence[str] | None = None) -> int:
    """Executa o loop principal da interface desktop PySide6."""
    from PySide6.QtWidgets import QApplication

    from anonimizador.ui.main_window import MainWindow

    settings = AppSettings()
    configure_logging(settings.log_level)

    qt_args = list(argv) if argv is not None else []
    app = QApplication.instance()
    if app is None:
        app = QApplication(qt_args)
    assert isinstance(app, QApplication)
    app.setApplicationName(settings.app_name)
    app.setApplicationVersion(__version__)

    window = MainWindow(settings=settings)
    window.show()
    return app.exec()
