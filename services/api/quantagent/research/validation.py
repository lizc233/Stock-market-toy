from __future__ import annotations


def normalize_symbol(value: str) -> str:
    symbol = value.strip().upper()
    if not symbol or len(symbol) > 32:
        raise ValueError("symbol must contain 1-32 characters")
    allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-")
    if any(character not in allowed for character in symbol):
        raise ValueError("symbol contains unsupported characters")
    return symbol


def normalize_group_name(value: str) -> str:
    name = " ".join(value.split())
    if not name:
        raise ValueError("group name cannot be empty")
    if len(name) > 64:
        raise ValueError("group name cannot exceed 64 characters")
    return name

