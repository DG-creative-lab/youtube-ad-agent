"""Zero-network fake task and bounded real WAV parsing for local conformance."""
import hashlib
import base64
import json
from io import BytesIO
from pathlib import Path
from re import fullmatch
import wave

from campaign_agent.domain.task_measurement import FAKE_PROVIDER as FAKE_DEMO_PROVIDER


class WavDemoVerifier:
    def verify(self, content):
        if type(content) is not bytes or not 44 < len(content) <= 1_000_000:
            raise ValueError('Demo output must be bounded WAV bytes')
        try:
            with wave.open(BytesIO(content), 'rb') as audio:
                frames, rate = audio.getnframes(), audio.getframerate()
                channels, width = audio.getnchannels(), audio.getsampwidth()
                if (audio.getcomptype() != 'NONE' or channels not in {1, 2} or width not in {1, 2}
                        or not 8000 <= rate <= 48000 or not 0 < frames <= rate * 30):
                    raise ValueError('Unsupported playable demo format')
                payload = audio.readframes(frames)
                if len(payload) != frames * channels * width:
                    raise ValueError('Truncated demo output')
                duration = frames * 1000 // rate
                if duration <= 0:
                    raise ValueError('Empty demo duration')
        except (wave.Error, EOFError) as error:
            raise ValueError('Malformed demo output') from error
        return {'sha256': hashlib.sha256(content).hexdigest(), 'format': 'wav',
                'duration_ms': duration, 'verifier': 'bounded-wav-parser/v1'}


class FakeDemoTaskProvider:
    """Synthesizes a test tone, never speech or product output. Receipts stay synthetic."""
    def __init__(self, clock, receipt_directory=None):
        self.clock = clock
        self.receipt_directory = Path(receipt_directory) if receipt_directory is not None else None
        self.calls, self.reads, self.results = [], [], {}

    def descriptor(self):
        return dict(FAKE_DEMO_PROVIDER)

    @staticmethod
    def wav():
        buffer = BytesIO()
        with wave.open(buffer, 'wb') as audio:
            audio.setnchannels(1)
            audio.setsampwidth(2)
            audio.setframerate(8000)
            audio.writeframes(bytes([0, 32, 0, 224]) * 4000)
        return buffer.getvalue()

    def submit(self, job, text):
        self.calls.append(job['id'])
        result = {'job_id': job['id'], 'receipt_id': 'fake-success-' + job['id'], 'status': 'succeeded',
                  'occurred_at_ms': self.clock(), 'content': self.wav()}
        self.results[job['id']] = result
        if self.receipt_directory is not None:
            path = self.receipt_path(job['id'])
            path.parent.mkdir(parents=True, exist_ok=True)
            receipt = {'schema': 'local-fake-demo-receipt/v1', 'provider': self.descriptor(),
                       'input_sha256': job['input_sha256'],
                       'result': result | {'content': base64.b64encode(result['content']).decode('ascii')}}
            temporary = path.with_suffix('.pending')
            temporary.write_text(json.dumps(receipt))
            temporary.replace(path)
        return dict(result)

    def receipt_path(self, job_id):
        if not fullmatch('taskj_[0-9a-f]{32}', job_id):
            raise ValueError('Unsupported fake job identity')
        return self.receipt_directory / (job_id + '.json')

    def observe(self, job):
        self.reads.append(job['id'])
        if self.receipt_directory is not None:
            path = self.receipt_path(job['id'])
            if path.exists():
                if path.stat().st_size > 1_500_000:
                    raise ValueError('Fake receipt exceeds its local bound')
                receipt = json.loads(path.read_text())
                if (receipt['schema'] != 'local-fake-demo-receipt/v1' or receipt['provider'] != self.descriptor()
                        or receipt['input_sha256'] != job['input_sha256']):
                    raise ValueError('Fake receipt belongs to another request')
                result = receipt['result']
                return result | {'content': base64.b64decode(result['content'], validate=True)}
        return dict(self.results.get(job['id'], {'job_id': job['id'], 'receipt_id': 'uncertain-' + job['id'],
                    'status': 'unknown', 'occurred_at_ms': job['requested_at_ms'], 'content': None}))
