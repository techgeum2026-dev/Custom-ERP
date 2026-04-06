from django.conf import settings
from django.contrib.auth.hashers import check_password
from django.utils import timezone
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User
from apps.accounts.services.otp_service import get_redis_client


def create_user(email: str, full_name: str, password: str | None = None, is_verified: bool = False) -> User:
    return User.objects.create_user(
        email=email,
        password=password,
        full_name=full_name,
        is_verified=is_verified,
        is_active=True,
    )


def verify_password(user: User, raw_password: str) -> bool:
    if not user.password_hash:
        return False
    return check_password(raw_password, user.password_hash)


def generate_jwt(user: User) -> dict:
    refresh = RefreshToken.for_user(user)
    refresh['email'] = user.email
    refresh['is_verified'] = user.is_verified
    refresh['organization_ids'] = [str(m.organization_id) for m in user.memberships.all()]

    user.last_login = timezone.now()
    user.save(update_fields=['last_login', 'updated_at'])

    return {
        'access': str(refresh.access_token),
        'refresh': str(refresh),
    }


def record_login_failure(email: str, ip_address: str):
    redis_client = get_redis_client()
    email_key = f'login_fail_email:{email.lower()}'
    ip_key = f'login_fail_ip:{ip_address}'

    for key in (email_key, ip_key):
        count = redis_client.incr(key)
        if count == 1:
            redis_client.expire(key, settings.LOGIN_FAILURE_WINDOW_SECONDS)


def is_login_rate_limited(email: str, ip_address: str) -> bool:
    redis_client = get_redis_client()
    email_count = int(redis_client.get(f'login_fail_email:{email.lower()}') or 0)
    ip_count = int(redis_client.get(f'login_fail_ip:{ip_address}') or 0)
    return (
        email_count >= settings.LOGIN_FAILURE_LIMIT_PER_EMAIL
        or ip_count >= settings.LOGIN_FAILURE_LIMIT_PER_IP
    )


def reset_login_failures(email: str, ip_address: str):
    redis_client = get_redis_client()
    redis_client.delete(f'login_fail_email:{email.lower()}')
    redis_client.delete(f'login_fail_ip:{ip_address}')
