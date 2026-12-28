"""Geradores de PDFs sintéticos (sem dados pessoais reais) para testes automatizados."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFont


def create_text_pdf(
    output_path: Path,
    pages_text: list[str],
    *,
    rotation: int = 0,
    password: str | None = None,
    metadata: dict[str, str] | None = None,
    attachment: tuple[str, bytes] | None = None,
) -> Path:
    """Cria um PDF sintético com texto pesquisável e opções de rotação, senha, metadados e anexo."""
    doc = pymupdf.open()
    for text in pages_text:
        page = doc.new_page(width=595, height=842)  # A4 em pontos
        if text:
            rect = pymupdf.Rect(50, 60, 545, 780)
            page.insert_textbox(rect, text, fontsize=12, fontname="helv")
        if rotation:
            page.set_rotation(rotation)

    if metadata:
        doc.set_metadata(metadata)

    if attachment is not None:
        att_name, att_data = attachment
        doc.embfile_add(att_name, att_data)

    if password:
        perm = int(pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_COPY)
        doc.save(
            str(output_path),
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            user_pw=password,
            owner_pw=f"{password}_owner",
            permissions=perm,
        )
    else:
        doc.save(str(output_path))
    doc.close()
    return output_path


def create_scanned_image_pdf(
    output_path: Path,
    pages_lines: list[list[str]],
    *,
    dpi: int = 200,
    rotation: int = 0,
) -> Path:
    """Cria um PDF digitalizado (somente imagem rasterizada, sem camada de texto)."""
    doc = pymupdf.open()
    width_px = int(8.27 * dpi)
    height_px = int(11.69 * dpi)

    for lines in pages_lines:
        img = Image.new("RGB", (width_px, height_px), color=(255, 255, 255))
        draw = ImageDraw.Draw(img)
        font = _load_test_font(size=max(24, int(dpi * 0.16)))
        y = int(dpi * 0.8)
        for line in lines:
            draw.text((int(dpi * 0.7), y), line, fill=(0, 0, 0), font=font)
            y += int(dpi * 0.35)

        buf = BytesIO()
        img.save(buf, format="PNG")
        page = doc.new_page(width=595, height=842)
        page.insert_image(page.rect, stream=buf.getvalue())
        if rotation:
            page.set_rotation(rotation)

    doc.save(str(output_path))
    doc.close()
    return output_path


def create_mixed_pdf(
    output_path: Path,
    native_text: str,
    scanned_lines: list[str],
    *,
    dpi: int = 200,
) -> Path:
    """Cria um PDF misto: página 1 com texto nativo e página 2 digitalizada (somente imagem)."""
    doc = pymupdf.open()

    # Página 1: texto nativo
    page1 = doc.new_page(width=595, height=842)
    page1.insert_textbox(pymupdf.Rect(50, 60, 545, 780), native_text, fontsize=12, fontname="helv")

    # Página 2: imagem rasterizada sem camada de texto
    width_px = int(8.27 * dpi)
    height_px = int(11.69 * dpi)
    img = Image.new("RGB", (width_px, height_px), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = _load_test_font(size=max(24, int(dpi * 0.16)))
    y = int(dpi * 0.8)
    for line in scanned_lines:
        draw.text((int(dpi * 0.7), y), line, fill=(0, 0, 0), font=font)
        y += int(dpi * 0.35)

    buf = BytesIO()
    img.save(buf, format="PNG")
    page2 = doc.new_page(width=595, height=842)
    page2.insert_image(page2.rect, stream=buf.getvalue())

    doc.save(str(output_path))
    doc.close()
    return output_path


def _load_test_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for font_path in candidates:
        if Path(font_path).exists():
            return ImageFont.truetype(font_path, size=size)
    return ImageFont.load_default()
