import json
import secrets
import time
from dataclasses import dataclass
from functools import lru_cache

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from redis import Redis


@dataclass
class OTPValidationResult:
    is_valid: bool
    code: str


def generate_otp() -> str:
    return ''.join(str(secrets.randbelow(10)) for _ in range(settings.OTP_CODE_LENGTH))


def hash_otp(otp: str) -> str:
    return make_password(otp, hasher='bcrypt_sha256')


@lru_cache(maxsize=1)
def get_redis_client() -> Redis:
    return Redis.from_url(settings.REDIS_URL, decode_responses=True)


def _otp_key(email: str, purpose: str) -> str:
    return f'otp:{purpose}:{email.lower()}'


def _otp_rate_key(email: str, purpose: str) -> str:
    window = int(time.time() // 3600)
    return f'otp:rate:{purpose}:{email.lower()}:{window}'


def _reset_verified_key(email: str) -> str:
    return f'reset_verified:{email.lower()}'


def _load_payload(raw_payload: str | None) -> dict | None:
    if not raw_payload:
        return None
    try:
        return json.loads(raw_payload)
    except json.JSONDecodeError:
        return None


def _write_payload(redis_client: Redis, key: str, payload: dict, ttl: int):
    redis_client.set(key, json.dumps(payload), ex=ttl)


def create_otp(email: str, purpose: str = 'verify') -> str:
    redis_client = get_redis_client()
    _enforce_send_limit(redis_client, email, purpose)

    otp = generate_otp()
    key = _otp_key(email, purpose)
    now = int(time.time())
    payload = {
        'hashed_otp': hash_otp(otp),
        'attempts': 0,
        'created_at': now,
        'resend_count': 0,
        'last_sent_at': now,
    }
    _write_payload(redis_client, key, payload, settings.OTP_EXPIRY_SECONDS)
    return otp


def handle_resend_logic(email: str, purpose: str = 'verify') -> str:
    redis_client = get_redis_client()
    _enforce_send_limit(redis_client, email, purpose)

    key = _otp_key(email, purpose)
    current_payload = _load_payload(redis_client.get(key))
    now = int(time.time())

    if current_payload:
        elapsed = now - int(current_payload.get('last_sent_at', now))
        if elapsed < settings.OTP_RESEND_COOLDOWN_SECONDS:
            raise ValueError('Please wait before requesting another OTP.')

    otp = generate_otp()
    payload = {
        'hashed_otp': hash_otp(otp),
        'attempts': 0,
        'created_at': now,
        'resend_count': int((current_payload or {}).get('resend_count', 0)) + 1,
        'last_sent_at': now,
    }
    _write_payload(redis_client, key, payload, settings.OTP_EXPIRY_SECONDS)
    return otp


def verify_otp(email: str, otp: str, purpose: str = 'verify') -> OTPValidationResult:
    redis_client = get_redis_client()
    key = _otp_key(email, purpose)

    payload = _load_payload(redis_client.get(key))
    if not payload:
        return OTPValidationResult(is_valid=False, code='OTP_EXPIRED')

    attempts = int(payload.get('attempts', 0))
    if attempts >= settings.OTP_MAX_ATTEMPTS:
        redis_client.delete(key)
        return OTPValidationResult(is_valid=False, code='OTP_MAX_ATTEMPTS')

    if check_password(otp, payload['hashed_otp']):
        redis_client.delete(key)
        return OTPValidationResult(is_valid=True, code='OTP_VERIFIED')

    attempts += 1
    if attempts >= settings.OTP_MAX_ATTEMPTS:
        redis_client.delete(key)
        return OTPValidationResult(is_valid=False, code='OTP_MAX_ATTEMPTS')

    payload['attempts'] = attempts
    ttl = redis_client.ttl(key)
    _write_payload(redis_client, key, payload, max(ttl, 1))
    return OTPValidationResult(is_valid=False, code='OTP_INVALID')


def mark_password_reset_verified(email: str):
    redis_client = get_redis_client()
    redis_client.set(_reset_verified_key(email), '1', ex=settings.RESET_VERIFIED_TTL_SECONDS)


def ensure_password_reset_allowed(email: str) -> bool:
    redis_client = get_redis_client()
    return bool(redis_client.exists(_reset_verified_key(email)))


def consume_password_reset_grant(email: str):
    redis_client = get_redis_client()
    redis_client.delete(_reset_verified_key(email))


def _enforce_send_limit(redis_client: Redis, email: str, purpose: str):
    key = _otp_rate_key(email, purpose)
    current_count = redis_client.incr(key)
    if current_count == 1:
        redis_client.expire(key, settings.OTP_SEND_WINDOW_SECONDS)

    if current_count > settings.OTP_MAX_SEND_PER_WINDOW:
        raise ValueError('Too many OTP requests. Try again later.')
