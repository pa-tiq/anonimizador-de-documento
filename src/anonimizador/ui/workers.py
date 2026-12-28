"""Workers assíncronos em QThread para não bloquear a interface PySide6."""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from anonimizador.config.settings import AppSettings
from anonimizador.domain.exceptions import AnonimizadorError, EncryptedDocumentError
from anonimizador.domain.models import DocumentJob, ProcessingStatus
from anonimizador.services.detection_service import DetectionService
from anonimizador.services.export_service import ExportService
from anonimizador.services.extraction_service import ExtractionService
from anonimizador.services.ocr_service import OcrService
from anonimizador.services.pdf_service import PdfService

logger = logging.getLogger(__name__)


class AnalysisWorker(QThread):
    """Executa extração, OCR local (quando necessário) e detecção de PII em background."""

    progress_changed = Signal(int, int, str)
    analysis_finished = Signal(object)  # DocumentJob
    analysis_cancelled = Signal()
    password_required = Signal(str)
    analysis_failed = Signal(str)

    def __init__(
        self,
        pdf_path: Path,
        *,
        password: str | None = None,
        settings: AppSettings | None = None,
        parent: object | None = None,
    ) -> None:
        super().__init__(parent)  # type: ignore[arg-type]
        self._pdf_path = pdf_path
        self._password = password
        self._settings = settings or AppSettings()
        self._cancel_event = threading.Event()

    def request_cancel(self) -> None:
        """Solicita cancelamento cooperativo do processamento."""
        self._cancel_event.set()

    def is_cancel_requested(self) -> bool:
        return self._cancel_event.is_set()

    def run(self) -> None:
        try:
            self.progress_changed.emit(0, 100, "Abrindo e validando documento PDF...")
            pdf_service = PdfService(settings=self._settings)
            ocr_service = (
                OcrService(settings=self._settings, pdf_service=pdf_service)
                if self._settings.ocr_enabled
                else None
            )
            extraction_service = ExtractionService(
                settings=self._settings,
                pdf_service=pdf_service,
                ocr_service=ocr_service,
            )

            def on_extract_progress(current: int, total: int) -> None:
                pct = int((current / max(total, 1)) * 70)
                self.progress_changed.emit(
                    pct,
                    100,
                    f"Extraindo texto/OCR da página {current} de {total}...",
                )

            job: DocumentJob = extraction_service.extract_document(
                self._pdf_path,
                password=self._password,
                progress_cb=on_extract_progress,
                cancel_check=self.is_cancel_requested,
            )

            if self.is_cancel_requested() or job.status == ProcessingStatus.CANCELLED:
                self.analysis_cancelled.emit()
                return

            self.progress_changed.emit(75, 100, "Detectando possíveis dados pessoais localmente...")
            detector = DetectionService(settings=self._settings)
            detector.analyze_job(job)

            if self.is_cancel_requested():
                self.analysis_cancelled.emit()
                return

            job.status = ProcessingStatus.READY_FOR_REVIEW
            self.progress_changed.emit(100, 100, "Análise concluída.")
            self.analysis_finished.emit(job)
        except EncryptedDocumentError as exc:
            self.password_required.emit(str(exc))
        except AnonimizadorError as exc:
            self.analysis_failed.emit(str(exc))
        except Exception as exc:
            logger.exception("Erro inesperado durante a análise do PDF: %s", type(exc).__name__)
            self.analysis_failed.emit(
                "Ocorreu um erro inesperado ao analisar o documento. "
                "Verifique se o PDF é válido e tente novamente."
            )


class ExportWorker(QThread):
    """Executa redaction, achatamento e validação de segurança em background."""

    progress_changed = Signal(int, int, str)
    export_finished = Signal(object)  # ProcessingReport
    export_failed = Signal(str)

    def __init__(
        self,
        job: DocumentJob,
        output_path: Path,
        *,
        password: str | None = None,
        settings: AppSettings | None = None,
        parent: object | None = None,
    ) -> None:
        super().__init__(parent)  # type: ignore[arg-type]
        self._job = job
        self._output_path = output_path
        self._password = password
        self._settings = settings or AppSettings()
        self._cancel_event = threading.Event()

    def request_cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        try:
            service = ExportService(settings=self._settings)
            report = service.export_anonymized_pdf(
                self._job,
                self._output_path,
                password=self._password,
                progress_cb=lambda cur, tot, msg: self.progress_changed.emit(cur, tot, msg),
                cancel_check=self._cancel_event.is_set,
            )
            self.export_finished.emit(report)
        except AnonimizadorError as exc:
            self.export_failed.emit(str(exc))
        except Exception as exc:
            logger.exception("Erro inesperado na exportação: %s", type(exc).__name__)
            self.export_failed.emit(
                "Ocorreu um erro inesperado durante a exportação segura do PDF."
            )
