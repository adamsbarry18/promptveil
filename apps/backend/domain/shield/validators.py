"""Checksum and format validators for structured PII.

Used by scanners, entity guards, and the (frozen) corpus generator. Keep this
module free of ``domain.shield.evaluation`` so scanners can depend on it.
"""

from __future__ import annotations

import hashlib
import ipaddress
import re

FORBIDDEN_NINO_PREFIXES = frozenset({"BG", "GB", "KN", "NK", "NT", "TN", "ZZ"})

_B58_ALPHABET = b"123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_BECH32_CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"

_CRYPTO_SHAPE_RE = re.compile(r"(bc1|[13])[a-zA-HJ-NP-Z0-9]{25,59}")

DEA_FIRST_LETTERS = frozenset("ABCDEFGHJKLMPRSTUX")
_DEA_SHAPE_RE = re.compile(
    r"^(?P<first>[ABCDEFGHJKLMPRSTUXabcdefghjklmprstux])"
    r"(?P<second>[A-Za-z9])"
    r"(?P<body>\d{6})"
    r"(?P<check>\d)$"
)

_URL_OK_RE = re.compile(
    r"(?i)^(?:https?://|www\d{0,3}\.)?"
    r"(?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+"
    r"(?:com|org|net|edu|gov|io|dev|app|test)"
    r"(?::\d{2,5})?"
    r"(?:/[^\s<>\"']*)?$"
)


def luhn_ok(number: str) -> bool:
    digits = [int(char) for char in number if char.isdigit()]
    if len(digits) < 12:
        return False
    total = 0
    for index, digit in enumerate(reversed(digits)):
        if index % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def luhn_check_digit(body: str) -> str:
    """Return the Luhn check digit for a digit-only PAN body (no check digit)."""
    digits = [int(char) for char in body if char.isdigit()]
    if not digits:
        raise ValueError("luhn body must contain digits")
    total = 0
    # Check digit is even index from the right (index 0); body ends at index 1.
    for index, digit in enumerate(reversed(digits), start=1):
        if index % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return str((10 - (total % 10)) % 10)


def iban_ok(iban: str) -> bool:
    compact = "".join(char for char in iban if char.isalnum()).upper()
    if len(compact) < 15:
        return False
    rearranged = compact[4:] + compact[:4]
    numeric = "".join(str(ord(char) - 55) if char.isalpha() else char for char in rearranged)
    return int(numeric) % 97 == 1


def iban_check_digits(country: str, bban: str) -> str:
    """Return the two IBAN check digits for ``country`` + ``bban`` (mod-97)."""
    country = country.upper()
    bban = "".join(char for char in bban if char.isalnum()).upper()
    rearranged = bban + country + "00"
    numeric = "".join(str(ord(char) - 55) if char.isalpha() else char for char in rearranged)
    return f"{98 - (int(numeric) % 97):02d}"


def fr_nir_key(body13: str) -> str:
    return f"{97 - (int(body13) % 97):02d}"


def fr_nir_ok(value: str) -> bool:
    digits = "".join(char for char in value if char.isdigit())
    if len(digits) != 15 or not digits[:13].isdigit():
        return False
    return digits[13:] == fr_nir_key(digits[:13])


def looks_structured_ssn(value: str) -> bool:
    """True when value matches AAA-GG-SSSS shape (validity checked separately)."""
    parts = value.split("-")
    return (
        len(parts) == 3
        and all(part.isdigit() for part in parts)
        and len(parts[0]) == 3
        and len(parts[1]) == 2
        and len(parts[2]) == 4
    )


def us_ssn_ok(value: str) -> bool:
    if not looks_structured_ssn(value):
        return False
    area, group, serial = value.split("-")
    if area in {"000", "666"} or area.startswith("9"):
        return False
    if group == "00" or serial == "0000":
        return False
    return True


def looks_like_fr_driving_license(value: str) -> bool:
    """Near-miss FR driving-license shape (1–2 letters, 6 digits; not FR passport 5d)."""
    return bool(re.fullmatch(r"[0-9]{2}[\s.-]?[A-Z]{1,2}[\s.-]?[0-9]{6}", value.strip(), re.I))


def fr_driving_license_ok(value: str) -> bool:
    """FR driving license shape: 2 digits + 2 letters + 6 digits."""
    return bool(re.fullmatch(r"[0-9]{2}[\s.-]?[A-Z]{2}[\s.-]?[0-9]{6}", value.strip(), re.I))


def fr_id_card_ok(value: str) -> bool:
    """FR national ID shape: 12 digits, optional 3-3-3-3 separators."""
    return bool(re.fullmatch(r"[0-9]{12}|[0-9]{3}([\s.-]?[0-9]{3}){3}", value.strip()))


def phone_ok(value: str) -> bool:
    """Phone shapes: separators or +/00 prefix; reject bare digit runs."""
    text = value.strip()
    if not text:
        return False
    digits = "".join(char for char in text if char.isdigit())
    if not (8 <= len(digits) <= 15):
        return False
    if text.isdigit():
        return False
    if text.startswith("+") or text.startswith("00"):
        return True
    return any(sep in text for sep in " .-()/")


def fr_passport_ok(value: str) -> bool:
    """FR passport shapes: 2d+2L+5d or 2L+7d."""
    return bool(
        re.fullmatch(
            r"[0-9]{2}[A-Z]{2}[0-9]{5}|[A-Z]{2}[0-9]{7}",
            value.strip().upper(),
        )
    )


def uk_nhs_ok(value: str) -> bool:
    """UK NHS number: 10 digits with Presidio-compatible weighted checksum."""
    digits = "".join(char for char in value if char.isdigit())
    if len(digits) != 10:
        return False
    total = sum(int(char) * mult for char, mult in zip(digits, reversed(range(1, 11)), strict=True))
    return total % 11 == 0


def looks_like_uk_nino(value: str) -> bool:
    """UK NINO-shaped token (2 letters + 6 digits + optional letter), any prefix/suffix."""
    compact = re.sub(r"[\s.-]", "", value.strip().upper())
    return bool(re.fullmatch(r"[A-Z]{2}\d{6}[A-Z]?", compact))


def uk_nino_ok(value: str) -> bool:
    """UK NINO shape: 2 letters + 6 digits + A–D; QQ allowed; forbid BG/GB/…"""
    compact = re.sub(r"[\s.-]", "", value.strip().upper())
    if re.fullmatch(r"QQ\d{6}[A-D]", compact):
        return True
    match = re.fullmatch(r"([A-CEGHJ-PR-TW-Z]{2})(\d{6})([A-D])", compact)
    if not match:
        return False
    return match.group(1) not in FORBIDDEN_NINO_PREFIXES


def looks_like_us_driver_license(value: str) -> bool:
    """Near-miss US DL shape: one letter + 5–9 digits (valid corpus forms are 7/8)."""
    return bool(re.fullmatch(r"[A-Z]\d{5,9}", value.strip().upper()))


def us_driver_license_ok(value: str) -> bool:
    """Narrow corpus US DL shapes (letter + 7/8 digits), not full Presidio breadth."""
    return bool(re.fullmatch(r"[A-Z]\d{7}|[A-Z]\d{8}", value.strip().upper()))


def us_itin_ok(value: str) -> bool:
    """US ITIN: 9XX-XX-XXXX with IRS group ranges (area always starts with 9)."""
    compact = re.sub(r"[\s-]", "", value.strip())
    if not re.fullmatch(r"9\d{8}", compact):
        return False
    group = int(compact[3:5])
    return 50 <= group <= 65 or 70 <= group <= 88 or 90 <= group <= 92 or 94 <= group <= 99


def us_passport_ok(value: str) -> bool:
    """US passport shapes: 9 digits or letter + 8 digits."""
    return bool(re.fullmatch(r"\d{9}|[A-Z]\d{8}", value.strip().upper()))


def _b58decode(text: str) -> bytes | None:
    try:
        encoded = text.encode("ascii")
    except UnicodeEncodeError:
        return None
    n = 0
    for char in encoded:
        try:
            n = n * 58 + _B58_ALPHABET.index(char)
        except ValueError:
            return None
    full = n.to_bytes((n.bit_length() + 7) // 8 or 1, "big")
    pad = 0
    for char in encoded:
        if char == _B58_ALPHABET[0]:
            pad += 1
        else:
            break
    return b"\x00" * pad + full


def _btc_base58check_ok(address: str) -> bool:
    decoded = _b58decode(address)
    if decoded is None or len(decoded) < 5:
        return False
    body, checksum = decoded[:-4], decoded[-4:]
    digest = hashlib.sha256(hashlib.sha256(body).digest()).digest()[:4]
    return checksum == digest


def _bech32_polymod(values: list[int]) -> int:
    generator = [0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3]
    chk = 1
    for value in values:
        top = chk >> 25
        chk = (chk & 0x1FFFFFF) << 5 ^ value
        for i in range(5):
            chk ^= generator[i] if ((top >> i) & 1) else 0
    return chk


def _bech32_hrp_expand(hrp: str) -> list[int]:
    return [ord(x) >> 5 for x in hrp] + [0] + [ord(x) & 31 for x in hrp]


def _btc_bech32_ok(address: str) -> bool:
    """Presidio-compatible Bech32/Bech32m check for ``bc1…`` addresses."""
    if any(ord(x) < 33 or ord(x) > 126 for x in address):
        return False
    if address.lower() != address and address.upper() != address:
        return False
    bech = address.lower()
    pos = bech.rfind("1")
    if pos < 1 or pos + 7 > len(bech) or len(bech) > 90:
        return False
    if not all(x in _BECH32_CHARSET for x in bech[pos + 1 :]):
        return False
    hrp = bech[:pos]
    if hrp != "bc":
        return False
    data = [_BECH32_CHARSET.find(x) for x in bech[pos + 1 :]]
    const = _bech32_polymod(_bech32_hrp_expand(hrp) + data)
    return const in (1, 0x2BC830A3)


def looks_like_crypto(value: str) -> bool:
    """Bitcoin address shape (1/3/bc1) without checksum."""
    return _CRYPTO_SHAPE_RE.fullmatch(value.strip()) is not None


def crypto_ok(value: str) -> bool:
    """Bitcoin address shapes the corpus accepts (1/3/bc1 + checksum)."""
    text = value.strip()
    if not looks_like_crypto(text):
        return False
    if text.startswith(("1", "3")):
        return _btc_base58check_ok(text)
    return _btc_bech32_ok(text)


def aba_routing_ok(value: str) -> bool:
    """US ABA routing number: 9 digits with weighted checksum."""
    if len(value) != 9 or not value.isdigit():
        return False
    digits = [int(char) for char in value]
    total = (
        3 * (digits[0] + digits[3] + digits[6])
        + 7 * (digits[1] + digits[4] + digits[7])
        + (digits[2] + digits[5] + digits[8])
    )
    return total % 10 == 0


def us_bank_number_ok(value: str) -> bool:
    """US bank numbers: pure 8–12 digits; 9-digit values must pass ABA."""
    text = value.strip()
    if not text.isdigit() or not (8 <= len(text) <= 12):
        return False
    if len(text) == 9:
        return aba_routing_ok(text)
    return True


def ip_address_ok(value: str) -> bool:
    """IPv4/IPv6 shapes accepted by ``ipaddress`` validation."""
    try:
        ipaddress.ip_address(value.strip())
    except ValueError:
        return False
    return True


def url_ok(value: str) -> bool:
    """URL shapes the corpus accepts; reject email-shaped values."""
    text = value.strip()
    if not text or " " in text:
        return False
    if text.lower().startswith("mailto:") or ("@" in text and "://" not in text.split("@", 1)[0]):
        return False
    return _URL_OK_RE.fullmatch(text) is not None


def looks_like_medical_license(value: str) -> bool:
    """USA DEA certificate shape without checksum."""
    text = value.strip().replace("-", "").replace(" ", "")
    return _DEA_SHAPE_RE.fullmatch(text) is not None


def medical_license_ok(value: str) -> bool:
    """USA DEA certificate shapes the corpus accepts."""
    text = value.strip().replace("-", "").replace(" ", "")
    match = _DEA_SHAPE_RE.fullmatch(text)
    if match is None:
        return False
    if match.group("first").upper() not in DEA_FIRST_LETTERS:
        return False
    body = match.group("body")
    digits = [int(char) for char in body]
    even = digits[-1::-2]
    odd = digits[-2::-2]
    expected = (2 * sum(even) + sum(odd)) % 10
    return expected == int(match.group("check"))
