"""Janela principal do Anonimizador de Documentos (PySide6)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from anonimizador.config.settings import AppSettings
from anonimizador.domain.exceptions import AnonimizadorError, EncryptedDocumentError
from anonimizador.domain.models import DocumentJob, ProcessingReport
from anonimizador.services.export_service import suggest_output_path
from anonimizador.services.pdf_service import PdfService
from anonimizador.ui.review_window import ReviewWidget
from anonimizador.ui.workers import AnalysisWorker, ExportWorker


class DropAreaWidget(QWidget):
    """Área grande de arrastar e soltar PDFs na tela inicial."""

    file_dropped = Signal(Path)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setMinimumHeight(200)
        self.setStyleSheet(
            "QWidget { border: 2px dashed #94A3B8; border-radius: 10px; background: #F8FAFC; }"
        )

        layout = QVBoxLayout(self)
        self.label = QLabel(
            "Arraste e solte um arquivo PDF aqui\n\n"
            "ou use o botão 'Selecionar PDF' abaixo.\n"
            "(Processamento 100% local — nenhum dado sai do seu computador)",
            self,
        )
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setStyleSheet("border: none; color: #334155; font-size: 14px;")
        layout.addWidget(self.label)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        mime = event.mimeData()
        if mime.hasUrls():
            for url in mime.urls():
                if url.isLocalFile() and url.toLocalFile().lower().endswith(".pdf"):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        for url in event.mimeData().urls():
            if url.isLocalFile() and url.toLocalFile().lower().endswith(".pdf"):
                self.file_dropped.emit(Path(url.toLocalFile()))
                event.acceptProposedAction()
                return
        event.ignore()


class MainWindow(QMainWindow):
    """Janela principal em português brasileiro com tela inicial e tela de revisão."""

    def __init__(
        self,
        settings: AppSettings | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings or AppSettings()
        self.pdf_service = PdfService(settings=self.settings)

        self._selected_path: Path | None = None
        self._document_password: str | None = None
        self._analysis_worker: AnalysisWorker | None = None
        self._export_worker: ExportWorker | None = None

        self.setWindowTitle(self.settings.app_name)
        self.resize(1160, 760)
        self._build_ui()

    def _build_ui(self) -> None:
        self.stack = QStackedWidget(self)
        self.setCentralWidget(self.stack)

        # Página 0: Seleção e análise inicial
        home = QWidget(self.stack)
        home_layout = QVBoxLayout(home)
        home_layout.setContentsMargins(28, 24, 28, 24)
        home_layout.setSpacing(14)

        title = QLabel("Anonimizador de Documentos PDF", home)
        title.setStyleSheet("font-size: 20px; font-weight: bold; color: #0F172A;")
        home_layout.addWidget(title)

        self.drop_area = DropAreaWidget(home)
        self.drop_area.file_dropped.connect(self.select_pdf_path)
        home_layout.addWidget(self.drop_area, stretch=1)

        self.file_info_label = QLabel("Nenhum arquivo selecionado.", home)
        self.file_info_label.setStyleSheet("font-size: 13px; color: #1E293B;")
        home_layout.addWidget(self.file_info_label)

        actions_row = QHBoxLayout()
        self.select_button = QPushButton("Selecionar PDF", home)
        self.select_button.clicked.connect(self._on_select_file_dialog)

        self.analyze_button = QPushButton("Analisar documento", home)
        self.analyze_button.setEnabled(False)
        self.analyze_button.setStyleSheet(
            "background-color: #1D4ED8; color: white; font-weight: bold; padding: 6px 16px;"
        )
        self.analyze_button.clicked.connect(self.start_analysis)

        self.cancel_button = QPushButton("Cancelar", home)
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self.cancel_analysis)

        self.reset_button = QPushButton("Abrir outro documento", home)
        self.reset_button.setEnabled(False)
        self.reset_button.clicked.connect(self.reset_work)

        actions_row.addWidget(self.select_button)
        actions_row.addWidget(self.analyze_button)
        actions_row.addWidget(self.cancel_button)
        actions_row.addWidget(self.reset_button)
        actions_row.addStretch()
        home_layout.addLayout(actions_row)

        self.progress_bar = QProgressBar(home)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.hide()
        home_layout.addWidget(self.progress_bar)

        self.status_label = QLabel("", home)
        self.status_label.setStyleSheet("color: #475569;")
        home_layout.addWidget(self.status_label)

        # Página 1: Tela de revisão
        self.review_widget = ReviewWidget(settings=self.settings, parent=self.stack)
        self.review_widget.open_another_requested.connect(self.reset_work)
        self.review_widget.export_requested.connect(self._on_export_requested)

        self.stack.addWidget(home)
        self.stack.addWidget(self.review_widget)

    def _on_select_file_dialog(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Selecionar documento PDF",
            "",
            "Documentos PDF (*.pdf)",
        )
        if selected:
            self.select_pdf_path(Path(selected))

    def select_pdf_path(self, path: Path) -> bool:
        """Valida o PDF selecionado e exibe nome e número de páginas."""
        self._document_password = None
        try:
            summary = self.pdf_service.inspect_document(path)
        except EncryptedDocumentError:
            password, ok = QInputDialog.getText(
                self,
                "PDF protegido por senha",
                "Informe a senha do documento (não será salva):",
                QLineEdit.EchoMode.Password,
            )
            if not ok or not password:
                return False
            try:
                summary = self.pdf_service.inspect_document(path, password=password)
                self._document_password = password
            except AnonimizadorError as exc:
                QMessageBox.warning(self, "Não foi possível abrir o PDF", str(exc))
                return False
        except AnonimizadorError as exc:
            QMessageBox.warning(self, "Arquivo inválido", str(exc))
            return False

        self._selected_path = path
        self.file_info_label.setText(
            f"Arquivo selecionado: {path.name} — {summary.page_count} página(s)"
        )
        self.analyze_button.setEnabled(True)
        self.reset_button.setEnabled(True)
        self.status_label.setText("Pronto para analisar.")
        return True

    def start_analysis(self) -> None:
        """Inicia o processamento em segundo plano sem congelar a interface."""
        if self._selected_path is None:
            return
        if self._analysis_worker is not None and self._analysis_worker.isRunning():
            return

        self.analyze_button.setEnabled(False)
        self.select_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.progress_bar.setValue(0)
        self.progress_bar.show()
        self.status_label.setText("Iniciando análise local...")

        worker = AnalysisWorker(
            self._selected_path,
            password=self._document_password,
            settings=self.settings,
            parent=self,
        )
        worker.progress_changed.connect(self._on_analysis_progress)
        worker.analysis_finished.connect(self._on_analysis_finished)
        worker.analysis_cancelled.connect(self._on_analysis_cancelled)
        worker.analysis_failed.connect(self._on_analysis_failed)
        worker.password_required.connect(self._on_analysis_failed)
        self._analysis_worker = worker
        worker.start()

    def cancel_analysis(self) -> None:
        if self._analysis_worker is not None and self._analysis_worker.isRunning():
            self._analysis_worker.request_cancel()
            self.status_label.setText("Cancelando processamento...")
            self.cancel_button.setEnabled(False)

    def reset_work(self) -> None:
        """Cancela eventual trabalho e limpa os dados do documento da memória."""
        self.cancel_analysis()
        if self._analysis_worker is not None:
            self._analysis_worker.wait(2000)
            self._analysis_worker = None
        self._selected_path = None
        self._document_password = None
        self.review_widget.clear_job()
        self.file_info_label.setText("Nenhum arquivo selecionado.")
        self.status_label.setText("")
        self.progress_bar.hide()
        self.analyze_button.setEnabled(False)
        self.select_button.setEnabled(True)
        self.cancel_button.setEnabled(False)
        self.reset_button.setEnabled(False)
        self.stack.setCurrentIndex(0)

    def _on_analysis_progress(self, current: int, total: int, message: str) -> None:
        self.progress_bar.setMaximum(max(1, total))
        self.progress_bar.setValue(current)
        self.status_label.setText(message)

    def _on_analysis_finished(self, job: object) -> None:
        self.progress_bar.hide()
        self.cancel_button.setEnabled(False)
        self.select_button.setEnabled(True)
        self.analyze_button.setEnabled(True)
        if isinstance(job, DocumentJob):
            self.review_widget.load_job(job, password=self._document_password)
            self.stack.setCurrentIndex(1)

    def _on_analysis_cancelled(self) -> None:
        self.progress_bar.hide()
        self.cancel_button.setEnabled(False)
        self.select_button.setEnabled(True)
        self.analyze_button.setEnabled(self._selected_path is not None)
        self.status_label.setText("Análise cancelada pelo usuário.")

    def _on_analysis_failed(self, message: str) -> None:
        self.progress_bar.hide()
        self.cancel_button.setEnabled(False)
        self.select_button.setEnabled(True)
        self.analyze_button.setEnabled(self._selected_path is not None)
        self.status_label.setText("Falha na análise.")
        QMessageBox.critical(self, "Erro ao analisar documento", message)

    def _on_export_requested(self, job_obj: object) -> None:
        """Solicita o arquivo de destino e dispara o pipeline de exportação segura."""
        if not isinstance(job_obj, DocumentJob):
            return
        if self._export_worker is not None and self._export_worker.isRunning():
            return

        suggested = suggest_output_path(job_obj.source_path)
        dest_str, _ = QFileDialog.getSaveFileName(
            self,
            "Salvar PDF anonimizado",
            str(suggested),
            "Documentos PDF (*.pdf)",
        )
        if not dest_str:
            return

        output_path = Path(dest_str)
        if output_path.suffix.lower() != ".pdf":
            output_path = output_path.with_suffix(".pdf")

        if output_path.resolve() == job_obj.source_path.resolve():
            QMessageBox.warning(
                self,
                "Destino inválido",
                "O arquivo original não pode ser sobrescrito. Escolha outro nome.",
            )
            return

        self.start_export(job_obj, output_path)

    def start_export(self, job: DocumentJob, output_path: Path) -> None:
        """Executa exportação segura e validação em thread separada."""
        self.review_widget.export_button.setEnabled(False)
        self.review_widget.summary_label.setText("Exportando e validando PDF anonimizado...")

        worker = ExportWorker(
            job,
            output_path,
            password=self._document_password,
            settings=self.settings,
            parent=self,
        )
        worker.progress_changed.connect(
            lambda cur, _tot, msg: self.review_widget.summary_label.setText(f"{msg} ({cur}%)")
        )
        worker.export_finished.connect(self._on_export_finished)
        worker.export_failed.connect(self._on_export_failed)
        self._export_worker = worker
        worker.start()

    def _on_export_finished(self, report_obj: object) -> None:
        self.review_widget.export_button.setEnabled(True)
        if not isinstance(report_obj, ProcessingReport) or report_obj.output_path is None:
            return

        warnings_text = ""
        if report_obj.warnings:
            warnings_text = "\n\nAvisos:\n- " + "\n- ".join(report_obj.warnings)

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle("PDF anonimizado com sucesso")
        box.setText(
            f"Arquivo validado e salvo com sucesso: {report_obj.output_path.name}\n\n"
            f"Páginas processadas: {report_obj.total_pages} "
            f"(texto nativo: {report_obj.native_text_pages}, OCR: {report_obj.ocr_pages})\n"
            f"Regiões anonimizadas: {report_obj.redactions_applied}"
            f"{warnings_text}"
        )
        open_folder_btn = box.addButton("Abrir pasta de destino", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Fechar", QMessageBox.ButtonRole.AcceptRole)
        box.exec()

        if box.clickedButton() == open_folder_btn:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(report_obj.output_path.parent)))

    def _on_export_failed(self, message: str) -> None:
        self.review_widget.export_button.setEnabled(True)
        QMessageBox.critical(
            self,
            "Falha na exportação segura",
            message,
        )
