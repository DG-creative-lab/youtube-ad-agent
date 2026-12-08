"""Private, erasable local scene files with cross-process commit/withdrawal fencing."""
from contextlib import contextmanager
import base64
import fcntl
import hashlib
import json
from pathlib import Path
import re
import subprocess
from threading import RLock, local


class FileSceneEvidence:
    @staticmethod
    def decode(value):
        try: return base64.b64decode(value, validate=True)
        except (ValueError, TypeError): raise ValueError('Attach a base64-encoded MP4.') from None

    def __init__(self, directory):
        self.root = Path(directory)
        self.lock, self.depth = RLock(), local()

    @contextmanager
    def guard(self):
        with self.lock:
            self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
            depth = getattr(self.depth, 'value', 0)
            self.depth.value = depth + 1
            try:
                if depth:
                    yield
                else:
                    with (self.root / '.lock').open('a') as stream:
                        fcntl.flock(stream, fcntl.LOCK_EX)
                        try: yield
                        finally: fcntl.flock(stream, fcntl.LOCK_UN)
            finally:
                self.depth.value = depth

    def _file(self, scope, key):
        if not re.fullmatch('[0-9a-f]{64}', scope) or not re.fullmatch('[0-9a-f]{32}', key):
            raise ValueError('Use opaque scoped scene references.')
        folder = self.root / scope
        folder.mkdir(exist_ok=True, mode=0o700)
        return folder / key

    def put(self, scope, key, value, media):
        with self.guard():
            path = self._file(scope, key)
            encoded = json.dumps(value, ensure_ascii=False).encode()
            if len(encoded) > 32_000 or not 0 < len(media) <= 3_000_000:
                raise ValueError('Use at most 32 KB of evidence and 3 MB of MP4 media.')
            if path.with_suffix('.json').exists():
                if self.read(scope, key) != value or self.media(scope, key) != media:
                    raise ValueError('This source operation already has different content or was withdrawn.')
                return
            if len(list(path.parent.glob('*.mp4'))) >= 10:
                raise ValueError('This campaign has reached its ten-source evidence allowance.')
            pending = path.with_suffix('.pending')
            pending.write_bytes(media)
            pending.chmod(0o600)
            try:
                result = subprocess.run(['ffprobe', '-v', 'error', '-protocol_whitelist', 'pipe',
                    '-show_entries', 'format=duration,format_name', '-of', 'json', '-i', 'pipe:0'],
                    input=media, capture_output=True, timeout=5, check=True)
                info = json.loads(result.stdout)['format']
                if 'mp4' not in info['format_name'] or abs(float(info['duration']) * 1000 - value['duration_ms']) > 250:
                    raise ValueError('The supplied duration does not match this MP4.')
                pending.replace(path.with_suffix('.mp4'))
                document = path.with_suffix('.json.pending')
                document.write_bytes(encoded); document.chmod(0o600)
                document.replace(path.with_suffix('.json'))
            except (subprocess.SubprocessError, FileNotFoundError, KeyError, json.JSONDecodeError):
                raise ValueError('MP4 verification needs ffprobe and a valid bounded media file.') from None
            finally:
                pending.unlink(missing_ok=True)

    def read(self, scope, key):
        with self.guard():
            path = self._file(scope, key).with_suffix('.json')
            if not path.exists() or path.stat().st_size > 32_000:
                raise LookupError('Scene evidence is unavailable or withdrawn.')
            value = json.loads(path.read_bytes())
            if type(value) is not dict or value.get('withdrawn'):
                raise LookupError('Scene evidence was withdrawn.')
            return value

    def media(self, scope, key):
        with self.guard():
            value = self.read(scope, key)
            path = self._file(scope, key).with_suffix('.mp4')
            if not path.exists() or path.stat().st_size > 3_000_000:
                raise LookupError('Scene media is unavailable.')
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != value['media_sha256']:
                raise LookupError('Scene media changed; attach and assess a new version.')
            return raw

    def forget(self, scope, key):
        with self.guard():
            path = self._file(scope, key)
            path.with_suffix('.json').write_text('{"withdrawn":true}')
            path.with_suffix('.mp4').unlink(missing_ok=True)

    def discard_unreferenced(self, scope, key):
        with self.guard():
            path = self._file(scope, key)
            suffixes = ('.json', '.mp4', '.pending', '.json.pending')
            if not any(path.with_suffix(s).exists() for s in suffixes):
                return
            for suffix in ('.pending', '.json.pending'):
                path.with_suffix(suffix).unlink(missing_ok=True)
            self.forget(scope, key)
