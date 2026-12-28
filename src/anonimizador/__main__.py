"""Ponto de entrada CLI/desktop do Anonimizador de Documentos."""

from __future__ import annotations

import sys

from anonimizador.app import run_app


def main() -> int:
    """Inicia a aplicação desktop."""
    return run_app(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
