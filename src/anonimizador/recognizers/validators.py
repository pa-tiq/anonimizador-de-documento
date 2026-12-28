"""Validadores matemáticos e estruturais locais para documentos brasileiros."""

from __future__ import annotations

import re

_NON_DIGITS_RE = re.compile(r"\D+")

# DDDs válidos no Plano Nacional de Numeração (Anatel)
VALID_BR_DDDS: frozenset[int] = frozenset(
    {
        11,
        12,
        13,
        14,
        15,
        16,
        17,
        18,
        19,
        21,
        22,
        24,
        27,
        28,
        31,
        32,
        33,
        34,
        35,
        37,
        38,
        41,
        42,
        43,
        44,
        45,
        46,
        47,
        48,
        49,
        51,
        53,
        54,
        55,
        61,
        62,
        63,
        64,
        65,
        66,
        67,
        68,
        69,
        71,
        73,
        74,
        75,
        77,
        79,
        81,
        82,
        83,
        84,
        85,
        86,
        87,
        88,
        89,
        91,
        92,
        93,
        94,
        95,
        96,
        97,
        98,
        99,
    }
)


def digits_only(value: str) -> str:
    """Remove qualquer caractere não numérico."""
    return _NON_DIGITS_RE.sub("", value)


def is_valid_cpf(value: str) -> bool:
    """Valida CPF pelos dois dígitos verificadores (módulo 11)."""
    digits = digits_only(value)
    if len(digits) != 11:
        return False
    if digits == digits[0] * 11:
        return False

    nums = [int(ch) for ch in digits]

    sum1 = sum(nums[i] * (10 - i) for i in range(9))
    rem1 = (sum1 * 10) % 11
    dv1 = 0 if rem1 == 10 else rem1
    if nums[9] != dv1:
        return False

    sum2 = sum(nums[i] * (11 - i) for i in range(10))
    rem2 = (sum2 * 10) % 11
    dv2 = 0 if rem2 == 10 else rem2
    return nums[10] == dv2


def is_valid_cnpj(value: str) -> bool:
    """Valida CNPJ pelos dois dígitos verificadores (módulo 11)."""
    digits = digits_only(value)
    if len(digits) != 14:
        return False
    if digits == digits[0] * 14:
        return False

    nums = [int(ch) for ch in digits]
    weights1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    weights2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]

    rem1 = sum(nums[i] * weights1[i] for i in range(12)) % 11
    dv1 = 0 if rem1 < 2 else 11 - rem1
    if nums[12] != dv1:
        return False

    rem2 = sum(nums[i] * weights2[i] for i in range(13)) % 11
    dv2 = 0 if rem2 < 2 else 11 - rem2
    return nums[13] == dv2


def is_valid_br_phone(value: str) -> bool:
    """Valida telefone brasileiro (fixo 10 dígitos ou celular 11 dígitos com DDD válido)."""
    digits = digits_only(value)
    if digits.startswith("55") and len(digits) in {12, 13}:
        digits = digits[2:]

    if len(digits) not in {10, 11}:
        return False

    ddd = int(digits[:2])
    if ddd not in VALID_BR_DDDS:
        return False

    local = digits[2:]
    if local == local[0] * len(local):
        return False

    if len(local) == 9:
        # Celular brasileiro começa com 9 seguido de dígito 6..9 (ou 1..9 em faixas recentes)
        return local[0] == "9" and local[1] != "0"

    # Telefone fixo (8 dígitos) normalmente inicia com 2..5
    return local[0] in {"2", "3", "4", "5"}
