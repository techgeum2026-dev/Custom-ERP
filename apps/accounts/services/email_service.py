from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail


@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, retry_kwargs={'max_retries': 3})
def send_otp_email_task(self, *, email: str, otp: str, subject: str):
    send_mail(
        subject=subject,
        message=f'Your OTP is: {otp}. It expires in {settings.OTP_EXPIRY_SECONDS // 60} minutes.',
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[email],
        fail_silently=False,
    )


def send_otp_email(email: str, otp: str, subject: str):
    send_otp_email_task.delay(email=email, otp=otp, subject=subject)
