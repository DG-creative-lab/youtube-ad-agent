"""Private, exclusive evaluation artifacts shared by capability and ranking runs."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def redact(value, key):
    if isinstance(value, str):
        return value.replace(key, '[redacted]') if key else value
    if isinstance(value, list):
        return [redact(item, key) for item in value]
    if isinstance(value, dict):
        return {redact(k, key): redact(v, key) for k, v in value.items()}
    return value


def write_new(path, value):
    raw = json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False).encode() + b'\n'
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as output:
        output.write(raw)


def checkpoint(directory, report, key):
    """Replace only our own new report; preserve interrupted/unknown work visibly."""
    temporary = directory / '.report-next.json'
    write_new(temporary, redact(report, key))
    os.replace(temporary, directory / 'report.json')


def private_directory(path):
    path = Path(path).resolve()
    if not path.is_relative_to(ROOT / '.local') or path == ROOT / '.local':
        raise ValueError('use_a_new_directory_below_repo_dot_local')
    if path.exists():
        raise ValueError('output_already_exists')
    path.mkdir(parents=True, mode=0o700)
    path.chmod(0o700)
    return path
