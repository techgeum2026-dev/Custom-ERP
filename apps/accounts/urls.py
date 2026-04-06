from django.urls import path

from apps.accounts.views import (
    ForgotPasswordView,
    GoogleLoginView,
    LoginView,
    ResendOTPView,
    ResetPasswordView,
    SendOTPView,
    SignupView,
    VerifyOTPView,
    VerifyResetOTPView,
)

urlpatterns = [
    path('auth/signup'
         
         , SignupView.as_view(), name='signup'),
    path('auth/send-otp', SendOTPView.as_view(), name='send-otp'),
    path('auth/resend-otp', ResendOTPView.as_view(), name='resend-otp'),
    path('auth/verify-otp', VerifyOTPView.as_view(), name='verify-otp'),
    path('auth/login', LoginView.as_view(), name='login'),
    path('auth/google-login', GoogleLoginView.as_view(), name='google-login'),
    path('auth/forgot-password', ForgotPasswordView.as_view(), name='forgot-password'),
    path('auth/verify-reset-otp', VerifyResetOTPView.as_view(), name='verify-reset-otp'),
    path('auth/reset-password', ResetPasswordView.as_view(), name='reset-password'),
]
