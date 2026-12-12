"""Pure authorization URL policy. Account approval does not grant inference authority."""
from urllib.parse import urlencode, urlsplit
from campaign_agent.ports.inference import ProviderError
from campaign_agent.ports.provider_authorization import AuthorizationAttempt


def validate_callback(callback: str):
    u = urlsplit(callback or '')
    if (u.scheme != 'https' and not (u.scheme == 'http' and u.hostname in ('localhost', '127.0.0.1', '::1'))
            or u.username or u.password or not u.hostname or u.path != '/openrouter/callback' or u.query or u.fragment):
        raise ProviderError('invalid_request')


def authorization_request(a: AuthorizationAttempt):
    return {'state': a.state, 'expires_at': a.expires,
            'authorization_url': 'https://openrouter.ai/auth?' + urlencode({
                'callback_url': a.callback, 'code_challenge': a.challenge,
                'code_challenge_method': 'S256', 'state': a.state,
                'key_label': 'YouTube campaign agent', 'limit': '1.00', 'expiration': '1-hour'})}
