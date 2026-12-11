"""Fixed-origin, bounded PKCE code exchange. No retries, redirects or inference."""
import json
import re
from time import monotonic
from urllib.request import Request
from urllib.error import HTTPError
from campaign_agent.ports.inference import ForegroundCredential, ProviderError
from .openrouter_reviews import parse_json, send_request


class OpenRouterAuthorization:
    def __init__(self, *, transport=send_request, clock=monotonic):
        self.transport, self.clock = transport, clock

    def exchange(self, code, verifier):
        request = Request('https://openrouter.ai/api/v1/auth/keys', method='POST',
            headers={'Content-Type': 'application/json', 'Accept': 'application/json'},
            data=json.dumps({'code': code, 'code_verifier': verifier,
                             'code_challenge_method': 'S256'}).encode())
        started = self.clock()
        try:
            with self.transport(request, timeout=5) as response:
                raw = response.read(65537)
            if len(raw) > 65536 or self.clock() - started >= 5:
                raise ValueError()
            value = parse_json(raw)
            if not isinstance(value, dict) or value.get('error') or not isinstance(value.get('key'), str) or not re.fullmatch(r'sk-or-v1-[a-f0-9]{64}', value['key']):
                raise ValueError()
            return ForegroundCredential(value['key'])
        except HTTPError as error:
            error.close()
            raise ProviderError('authorization_unavailable') from None
        except Exception:
            # Never propagate provider bodies, code, verifier or credential.
            raise ProviderError('authorization_unavailable') from None
