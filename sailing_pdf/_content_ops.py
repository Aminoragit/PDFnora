# SPDX-License-Identifier: Apache-2.0
"""Read and rewrite one PDF text-showing operator in a decoded stream."""
from __future__ import annotations

import re
from decimal import Decimal


_WHITE = b"\x00\t\n\x0c\r "
_IGNORED = re.compile(rb"(?:[\x00\t\n\x0c\r ]+|%[^\r\n]*)*")
_TOKEN = re.compile(rb"[^()\[\]<>/{%\x00\t\n\x0c\r }]+")
_NUMBER = re.compile(rb"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")
_ESCAPES = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12}
_OPERATORS = {1: b"Tj", 2: b"TJ", 3: b"'", 4: b'"'}


def _literal(data: bytes, start: int) -> tuple[bytes, int]:
    chars = bytearray()
    depth, pos = 1, start + 1
    while pos < len(data):
        char = data[pos]
        pos += 1
        if char == ord("\\"):
            if pos == len(data):
                break
            char = data[pos]
            pos += 1
            if char in (10, 13):
                if char == 13 and data[pos:pos + 1] == b"\n":
                    pos += 1
                continue
            if 48 <= char <= 55:
                digits = pos - 1
                while pos < min(digits + 3, len(data)) and 48 <= data[pos] <= 55:
                    pos += 1
                char = int(data[digits:pos], 8) & 255
            else:
                char = _ESCAPES.get(char, char)
        elif char == ord("("):
            depth += 1
        elif char == ord(")"):
            depth -= 1
            if not depth:
                return bytes(chars), pos
        elif char == 13:
            if data[pos:pos + 1] == b"\n":
                pos += 1
            char = 10
        chars.append(char)
    raise ValueError("invalid_text_operator")


def _tokens(data: bytes):
    pos = 0
    while pos < len(data):
        pos = _IGNORED.match(data, pos).end()
        char = data[pos:pos + 1]
        if not char:
            break
        if char == b"(":
            value, pos = _literal(data, pos)
            yield "string", value
        elif char == b"<":
            end = data.find(b">", pos + 1)
            if end == -1:
                raise ValueError("invalid_text_operator")
            digits = data[pos + 1:end].translate(None, _WHITE)
            if len(digits) % 2:
                digits += b"0"
            try:
                yield "string", bytes.fromhex(digits.decode("ascii"))
            except ValueError:
                raise ValueError("invalid_text_operator") from None
            pos = end + 1
        elif char in (b"[", b"]"):
            yield "syntax", char
            pos += 1
        else:
            token = _TOKEN.match(data, pos)
            if token is None:
                raise ValueError("invalid_text_operator")
            value = token.group()
            yield ("number" if _NUMBER.fullmatch(value) else "syntax"), value
            pos = token.end()


def _parse(data: bytes, operator: int):
    tokens = list(_tokens(data))
    if not tokens or tokens.pop() != ("syntax", _OPERATORS.get(operator)):
        raise ValueError("invalid_text_operator")
    prefix = b""
    if operator == 2:
        if (len(tokens) < 2 or tokens[0] != ("syntax", b"[")
                or tokens[-1] != ("syntax", b"]")):
            raise ValueError("invalid_text_operator")
        tokens = tokens[1:-1]
    else:
        kinds = [kind for kind, _ in tokens]
        if operator == 4 and kinds == ["number", "number", "string"]:
            prefix = tokens[0][1] + b" Tw " + tokens[1][1] + b" Tc "
            tokens = tokens[2:]
        elif operator == 4 or kinds != ["string"]:
            raise ValueError("invalid_text_operator")
        if operator in (3, 4):
            prefix += b"T* "
    return prefix, tokens


def _formatted_number(number: Decimal) -> bytes:
    value = format(number, "f")
    return (value.rstrip("0").rstrip(".") if "." in value else value).encode("ascii")


def rewrite(data: bytes, operator: int, codes: list[tuple[bytes, float]],
            removed: set[int]) -> bytes:
    """Replace each removed code's own advance with a TJ displacement."""
    prefix, tokens = _parse(data, operator)
    pieces: list[bytes] = []
    kept = bytearray()
    pending: list[bytes | Decimal] = []

    def flush_number():
        if len(pending) == 1 and isinstance(pending[0], bytes):
            pieces.append(pending[0])
        elif pending:
            number = sum((Decimal(n.decode("ascii")) if isinstance(n, bytes)
                          else n for n in pending), Decimal(0))
            pieces.append(_formatted_number(number))
        pending.clear()

    def flush_string():
        if kept:
            pieces.append(b"<" + kept.hex().encode("ascii") + b">")
            kept.clear()

    index = 0
    for kind, value in tokens:
        if kind == "number":
            flush_string()
            pending.append(value)
            continue
        if kind != "string":
            raise ValueError("invalid_text_operator")
        pos = 0
        while pos < len(value):
            if index >= len(codes):
                raise ValueError("text_code_mapping_failed")
            code, advance = codes[index]
            end = pos + len(code)
            if not code or value[pos:end] != code:
                raise ValueError("text_code_mapping_failed")
            if index in removed:
                flush_string()
                pending.append(-Decimal(str(advance)))
            else:
                flush_number()
                kept.extend(value[pos:end])
            index += 1
            pos = end
    if index != len(codes):
        raise ValueError("text_code_mapping_failed")
    flush_string()
    flush_number()
    return prefix + b"[" + b" ".join(pieces) + b"] TJ"
