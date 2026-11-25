"""Gmail OAuth building blocks. NOT wired into Flask until owner authentication exists.
No persistent tokens; callers must protect token and OAuth flow state server-side.
"""
import base64
import hashlib
import hmac
import secrets
from urllib.parse import urlencode, urlparse

import requests

SCOPE = 'https://www.googleapis.com/auth/gmail.readonly'
AUTH_URL = 'https://accounts.google.com/o/oauth2/v2/auth'
TOKEN_URL = 'https://oauth2.googleapis.com/token'


def prepare_authorization(client_id, redirect_uri):
    """Generate a PKCE authorization request; retain state/verifier server-side only."""
    parsed = urlparse(redirect_uri)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError('A fixed HTTPS redirect URI is required')
    if not client_id:
        raise ValueError('Missing OAuth client ID')
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode('ascii')).digest()).rstrip(b'=').decode('ascii')
    query = urlencode({'client_id':client_id, 'redirect_uri':redirect_uri, 'response_type':'code',
                       'scope':SCOPE, 'state':state, 'code_challenge':challenge,
                       'code_challenge_method':'S256', 'access_type':'online'})
    return AUTH_URL+'?'+query, state, verifier


def exchange_code(client_id, client_secret, redirect_uri, expected_state, returned_state, verifier, code, http=requests):
    """Exchange the code once; a controlling caller must expire and consume state."""
    if not all(isinstance(x,str) and x for x in (client_id,client_secret,redirect_uri,expected_state,returned_state,verifier,code)):
        raise ValueError('Incomplete OAuth response')
    if not hmac.compare_digest(expected_state,returned_state):
        raise ValueError('OAuth state mismatch')
    parsed=urlparse(redirect_uri)
    if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError('A fixed HTTPS redirect URI is required')
    r=http.post(TOKEN_URL,data={'client_id':client_id,'client_secret':client_secret,'redirect_uri':redirect_uri,
        'grant_type':'authorization_code','code':code,'code_verifier':verifier}, timeout=15, allow_redirects=False)
    r.raise_for_status(); result=r.json()
    if not result.get('access_token') or result.get('token_type','').lower()!='bearer':
        raise ValueError('No valid access token returned')
    return result['access_token']
