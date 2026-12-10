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

    def put_reference(self, scope, key, value):
        """Erasable URL/consent reference, without downloading publisher media."""
        with self.guard():
            path=self._file(scope,key).with_suffix('.json')
            encoded=json.dumps(value,ensure_ascii=False).encode()
            if len(encoded)>32000: raise ValueError('Keep the video reference bounded.')
            if path.exists():
                if self.read(scope,key)!=value: raise ValueError('This source operation already has different content.')
                return
            if len(list(path.parent.glob('*.json')))>=100: raise ValueError('This campaign has reached its source allowance.')
            pending=path.with_suffix('.json.pending')
            pending.write_bytes(encoded);pending.chmod(0o600);pending.replace(path)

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

    def frames(self, scope, key, times_ms):
        if (type(times_ms) is not list or not 1 <= len(times_ms) <= 2
                or any(type(t) is not int or not 0 <= t < 600_000 for t in times_ms)):
            raise ValueError('Use at most two bounded source-frame positions.')
        media = self.media(scope, key)
        result = []
        for index, at in enumerate(times_ms):
            try:
                decoded = subprocess.run(['ffmpeg', '-v', 'info', '-protocol_whitelist', 'pipe',
                    '-threads', '1', '-i', 'pipe:0', '-an', '-sn', '-dn',
                    '-frames:v', '1', '-vf', 'setpts=PTS-STARTPTS,select=gte(t\\,' + str(at / 1000) + '),showinfo,scale=320:180:force_original_aspect_ratio=decrease,setsar=1',
                    '-threads', '1', '-q:v', '7', '-f', 'image2pipe', '-vcodec', 'mjpeg', 'pipe:1'],
                    input=media, capture_output=True, timeout=3, check=True)
                frame = decoded.stdout
            except (subprocess.SubprocessError, FileNotFoundError):
                raise ValueError('Frame inspection is unavailable; use a current playable source and local FFmpeg.') from None
            if not frame.startswith(b'\xff\xd8') or not frame.endswith(b'\xff\xd9') or len(frame) > 12_000:
                raise ValueError('This frame cannot fit the bounded inspection. Preview the source manually.')
            timing = re.search(rb'pts_time:([0-9]+(?:\.[0-9]+)?)', decoded.stderr)
            if timing is None:
                raise ValueError('The decoded frame has no supported presentation time.')
            actual = round(float(timing[1]) * 1000)
            if not at <= actual < 600_000:
                raise ValueError('The decoded frame time is unsupported.')
            result.append({'id': 'frame-' + str(index + 1), 'requested_ms':at, 'at_ms': actual, 'sha256': hashlib.sha256(frame).hexdigest(),
                'bytes': len(frame), 'image_url': 'data:image/jpeg;base64,' + base64.b64encode(frame).decode()})
        return result

    def discard_unreferenced(self, scope, key):
        with self.guard():
            path = self._file(scope, key)
            suffixes = ('.json', '.mp4', '.pending', '.json.pending')
            if not any(path.with_suffix(s).exists() for s in suffixes):
                return
            for suffix in ('.pending', '.json.pending'):
                path.with_suffix(suffix).unlink(missing_ok=True)
            self.forget(scope, key)
