from django.contrib.auth import get_user_model
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView

from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny

from accounts.admin_serializers import (
    ErrorResponseSerializer,
    LogoutRequestSerializer,
    MessageResponseSerializer,
    PasswordChangeSerializer,
    ProfileSerializer,
)
from accounts.auth_serializers import (
    ApprovedTokenObtainPairSerializer,
    StaffSelfRegistrationSerializer,
)
from accounts.services.audit import log_audit_event
from accounts.throttles import LoginRateThrottle


class LoginView(TokenObtainPairView):
    serializer_class = ApprovedTokenObtainPairSerializer
    throttle_scope = "login"
    throttle_classes = [LoginRateThrottle]

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code == status.HTTP_200_OK:
            email = request.data.get("email", "")
            user = get_user_model().objects.filter(email__iexact=email).first()
            log_audit_event(
                actor=user,
                action="login",
                instance=user,
                request=request,
                description="JWT login succeeded.",
            )
        else:
            log_audit_event(
                action="login_failed",
                model_name="accounts.User",
                request=request,
                description="JWT login failed.",
            )
        return response


class StaffSelfRegistrationView(generics.CreateAPIView):
    serializer_class = StaffSelfRegistrationSerializer
    permission_classes = [AllowAny]
    authentication_classes = []
    registration_role = None

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["registration_role"] = self.registration_role
        return context

    def perform_create(self, serializer):
        user = serializer.save()
        log_audit_event(
            actor=user,
            action="staff_registration_submitted",
            instance=user,
            request=self.request,
            description=(
                f"{user.role.name} registration submitted for admin approval."
            ),
        )


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        request=LogoutRequestSerializer,
        responses={
            200: MessageResponseSerializer,
            400: ErrorResponseSerializer,
            403: ErrorResponseSerializer,
        },
    )
    def post(self, request):
        refresh_token = request.data.get("refresh")
        if not refresh_token:
            return Response(
                {"error": "Refresh token is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            token = RefreshToken(refresh_token)
        except TokenError:
            return Response(
                {"error": "Invalid refresh token."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if str(token.get("user_id")) != str(request.user.pk):
            return Response(
                {"error": "Refresh token does not belong to this user."},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            token.blacklist()
        except TokenError:
            return Response(
                {"error": "Refresh token is invalid or already revoked."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        log_audit_event(
            actor=request.user,
            action="logout",
            instance=request.user,
            request=request,
            description="Refresh token was blacklisted.",
        )
        return Response(
            {"message": "Successfully logged out."},
            status=status.HTTP_200_OK,
        )


class ProfileView(generics.RetrieveUpdateAPIView):
    serializer_class = ProfileSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "put", "patch", "head", "options"]

    def get_object(self):
        return self.request.user

    def perform_update(self, serializer):
        user = serializer.save()
        changed_fields = sorted(serializer.validated_data.keys())
        log_audit_event(
            actor=self.request.user,
            action="profile_updated",
            instance=user,
            request=self.request,
            description=f"Updated profile fields: {', '.join(changed_fields)}",
        )


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        request=PasswordChangeSerializer,
        responses={200: MessageResponseSerializer},
    )
    def post(self, request):
        serializer = PasswordChangeSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        user = request.user
        user.set_password(serializer.validated_data["new_password"])
        user.save(update_fields=["password"])

        outstanding_tokens = OutstandingToken.objects.filter(user=user)
        for outstanding_token in outstanding_tokens:
            BlacklistedToken.objects.get_or_create(token=outstanding_token)

        log_audit_event(
            actor=user,
            action="password_changed",
            instance=user,
            request=request,
            description="Password changed; outstanding refresh tokens revoked.",
        )
        return Response(
            {"message": "Password changed successfully."},
            status=status.HTTP_200_OK,
        )
