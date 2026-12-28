"""Exceções de domínio da aplicação."""

from __future__ import annotations


class AnonimizadorError(Exception):
    """Exceção base para erros controlados da aplicação."""


class InvalidDocumentError(AnonimizadorError):
    """Arquivo inválido, inexistente, corrompido ou fora dos limites de segurança."""


class EncryptedDocumentError(AnonimizadorError):
    """Documento PDF protegido por senha (necessária ou incorreta)."""


class DocumentLimitError(InvalidDocumentError):
    """Documento excede limites configurados de tamanho, páginas ou resolução."""


class OcrUnavailableError(AnonimizadorError):
    """Tesseract ou dados de idioma não disponíveis localmente."""


class OcrProcessingError(AnonimizadorError):
    """Erro ao executar OCR local em uma página."""


class DetectionError(AnonimizadorError):
    """Erro durante a detecção de dados pessoais."""


class RedactionMappingError(AnonimizadorError):
    """Falha fail-closed ao mapear uma detecção selecionada para coordenadas PDF seguras."""


class ExportValidationError(AnonimizadorError):
    """Falha na validação obrigatória de segurança do PDF anonimizado."""
