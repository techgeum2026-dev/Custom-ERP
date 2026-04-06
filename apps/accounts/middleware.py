from rest_framework_simplejwt.authentication import JWTAuthentication


class JWTAuthenticationMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.jwt_authenticator = JWTAuthentication()

    def __call__(self, request):
        authorization_header = request.META.get('HTTP_AUTHORIZATION', '')
        if authorization_header.startswith('Bearer '):
            try:
                auth_result = self.jwt_authenticator.authenticate(request)
            except Exception:
                auth_result = None

            if auth_result:
                request.user = auth_result[0]

        return self.get_response(request)
