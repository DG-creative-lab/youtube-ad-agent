"""Bounded user text shared by brief and discovery values."""
import re


def request_text(value):
    if not isinstance(value,str) or not 1<=len(value.strip())<=1500:
        raise ValueError('Describe the brief in 1 to 1,500 characters.')
    if re.search(r'(?i)(?:sk-(?:or-v1-|proj-)?[a-z0-9_-]{16,}|bearer\s+[a-z0-9_.-]{20,}|AIza[a-z0-9_-]{35})',value):
        raise ValueError('Remove credentials from the brief. Use account controls for provider keys.')
    if any(ord(c)<32 and c not in '\n\t' for c in value):
        raise ValueError('Use plain brief text.')
    return value.strip()
