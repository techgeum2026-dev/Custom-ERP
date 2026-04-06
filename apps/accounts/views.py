from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.serializers import (
	ForgotPasswordSerializer,
	GoogleLoginSerializer,
	LoginSerializer,
	OTPVerifySerializer,
	ResetPasswordSerializer,
	SendOTPSerializer,
	SignupSerializer,
	VerifyResetOTPSerializer,
)
from apps.accounts.services import (
	create_otp,
	create_user,
	ensure_password_reset_allowed,
	generate_jwt,
	handle_resend_logic,
	mark_password_reset_verified,
	record_login_failure,
	reset_login_failures,
	send_otp_email,
	verify_google_token,
	verify_otp,
	verify_password,
)
from apps.accounts.services.auth_service import is_login_rate_limited
from apps.accounts.services.otp_service import consume_password_reset_grant

User = get_user_model()


class SignupView(APIView):
	permission_classes = [AllowAny]

	def post(self, request):
		serializer = SignupSerializer(data=request.data)
		serializer.is_valid(raise_exception=True)

		email = serializer.validated_data['email'].lower()
		if User.objects.filter(email=email).exists():
			return Response({'detail': 'User already exists.'}, status=status.HTTP_400_BAD_REQUEST)

		user = create_user(
			email=email,
			full_name=serializer.validated_data['full_name'],
			password=serializer.validated_data['password'],
			is_verified=False,
		)

		otp = create_otp(email=user.email, purpose='verify')
		send_otp_email(user.email, otp, subject='Verify your account')

		return Response({'detail': 'Signup successful. OTP sent.'}, status=status.HTTP_201_CREATED)


class SendOTPView(APIView):
	permission_classes = [AllowAny]

	def post(self, request):
		serializer = SendOTPSerializer(data=request.data)
		serializer.is_valid(raise_exception=True)

		email = serializer.validated_data['email'].lower()
		user = User.objects.filter(email=email).first()
		if not user:
			return Response({'detail': 'If this account exists, OTP has been sent.'}, status=status.HTTP_200_OK)

		otp = create_otp(email=email, purpose='verify')
		send_otp_email(email, otp, subject='Account verification OTP')
		return Response({'detail': 'OTP sent.'}, status=status.HTTP_200_OK)


class ResendOTPView(APIView):
	permission_classes = [AllowAny]

	def post(self, request):
		serializer = SendOTPSerializer(data=request.data)
		serializer.is_valid(raise_exception=True)

		email = serializer.validated_data['email'].lower()
		if not User.objects.filter(email=email).exists():
			return Response({'detail': 'If this account exists, OTP has been sent.'}, status=status.HTTP_200_OK)

		try:
			otp = handle_resend_logic(email=email, purpose='verify')
		except ValueError as exc:
			return Response({'detail': str(exc)}, status=status.HTTP_429_TOO_MANY_REQUESTS)

		send_otp_email(email, otp, subject='Account verification OTP')
		return Response({'detail': 'OTP sent.'}, status=status.HTTP_200_OK)


class VerifyOTPView(APIView):
	permission_classes = [AllowAny]

	def post(self, request):
		serializer = OTPVerifySerializer(data=request.data)
		serializer.is_valid(raise_exception=True)

		email = serializer.validated_data['email'].lower()
		otp = serializer.validated_data['otp']

		result = verify_otp(email=email, otp=otp, purpose='verify')
		if not result.is_valid:
			status_code = status.HTTP_429_TOO_MANY_REQUESTS if result.code == 'OTP_MAX_ATTEMPTS' else status.HTTP_400_BAD_REQUEST
			return Response({'detail': result.code}, status=status_code)

		user = User.objects.filter(email=email).first()
		if user:
			user.is_verified = True
			user.save(update_fields=['is_verified', 'updated_at'])

		return Response({'detail': 'OTP verified successfully.'}, status=status.HTTP_200_OK)


class LoginView(APIView):
	permission_classes = [AllowAny]

	def post(self, request):
		serializer = LoginSerializer(data=request.data)
		serializer.is_valid(raise_exception=True)

		email = serializer.validated_data['email'].lower()
		password = serializer.validated_data['password']
		ip_address = request.META.get('REMOTE_ADDR', '0.0.0.0')

		if is_login_rate_limited(email=email, ip_address=ip_address):
			return Response({'detail': 'Too many login attempts. Try again later.'}, status=status.HTTP_429_TOO_MANY_REQUESTS)

		user = User.objects.filter(email=email, is_active=True).first()
		if not user or not verify_password(user, password):
			record_login_failure(email=email, ip_address=ip_address)
			return Response({'detail': 'Invalid credentials.'}, status=status.HTTP_401_UNAUTHORIZED)

		if not user.is_verified:
			return Response({'detail': 'Account not verified.'}, status=status.HTTP_403_FORBIDDEN)

		reset_login_failures(email=email, ip_address=ip_address)
		tokens = generate_jwt(user)
		return Response(tokens, status=status.HTTP_200_OK)


class GoogleLoginView(APIView):
	permission_classes = [AllowAny]

	def post(self, request):
		serializer = GoogleLoginSerializer(data=request.data)
		serializer.is_valid(raise_exception=True)

		try:
			payload = verify_google_token(serializer.validated_data['token'])
		except ValueError as exc:
			return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

		email = payload.get('email', '').lower()
		name = payload.get('name', '') or email.split('@')[0]

		user, _ = User.objects.get_or_create(
			email=email,
			defaults={
				'full_name': name,
				'is_verified': True,
				'is_active': True,
				'password_hash': None,
			},
		)

		if not user.is_verified:
			user.is_verified = True
			user.save(update_fields=['is_verified', 'updated_at'])

		tokens = generate_jwt(user)
		return Response(tokens, status=status.HTTP_200_OK)


class ForgotPasswordView(APIView):
	permission_classes = [AllowAny]

	def post(self, request):
		serializer = ForgotPasswordSerializer(data=request.data)
		serializer.is_valid(raise_exception=True)

		email = serializer.validated_data['email'].lower()
		user = User.objects.filter(email=email, is_active=True).first()

		if user:
			try:
				otp = create_otp(email=email, purpose='reset')
				send_otp_email(email, otp, subject='Password reset OTP')
			except ValueError:
				pass

		return Response({'detail': 'If the account exists, reset OTP has been sent.'}, status=status.HTTP_200_OK)


class VerifyResetOTPView(APIView):
	permission_classes = [AllowAny]

	def post(self, request):
		serializer = VerifyResetOTPSerializer(data=request.data)
		serializer.is_valid(raise_exception=True)

		email = serializer.validated_data['email'].lower()
		otp = serializer.validated_data['otp']
		result = verify_otp(email=email, otp=otp, purpose='reset')

		if not result.is_valid:
			status_code = status.HTTP_429_TOO_MANY_REQUESTS if result.code == 'OTP_MAX_ATTEMPTS' else status.HTTP_400_BAD_REQUEST
			return Response({'detail': result.code}, status=status_code)

		mark_password_reset_verified(email)
		return Response({'detail': 'OTP verified.'}, status=status.HTTP_200_OK)


class ResetPasswordView(APIView):
	permission_classes = [AllowAny]

	def post(self, request):
		serializer = ResetPasswordSerializer(data=request.data)
		serializer.is_valid(raise_exception=True)

		email = serializer.validated_data['email'].lower()
		new_password = serializer.validated_data['new_password']

		if not ensure_password_reset_allowed(email):
			return Response({'detail': 'Reset OTP verification required.'}, status=status.HTTP_400_BAD_REQUEST)

		user = User.objects.filter(email=email, is_active=True).first()
		if not user:
			return Response({'detail': 'Password reset completed.'}, status=status.HTTP_200_OK)

		user.set_password(new_password)
		user.save(update_fields=['password', 'password_hash', 'updated_at'])
		consume_password_reset_grant(email)

		return Response({'detail': 'Password reset completed.'}, status=status.HTTP_200_OK)
