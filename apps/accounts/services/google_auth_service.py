from django.conf import settings
from google.auth.transport import requests
from google.oauth2 import id_token


def verify_google_token(token: str) -> dict:
    if not settings.GOOGLE_OAUTH_CLIENT_ID:
        raise ValueError('Google OAuth client ID is not configured.')

    payload = id_token.verify_oauth2_token(
        token,
        requests.Request(),
        settings.GOOGLE_OAUTH_CLIENT_ID,
    )

    if payload.get('email_verified') is not True:
        raise ValueError('Google account email is not verified.')

    return payload
