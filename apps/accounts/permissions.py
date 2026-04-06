from rest_framework.permissions import BasePermission


class IsVerifiedUser(BasePermission):
    message = 'User account is not verified.'

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_verified)
