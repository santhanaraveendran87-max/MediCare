from django.conf import settings
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import filters, generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from appointments.permissions import IsActiveUser
from common.clinical_dev import (
    ClinicalDevModeMixin,
    get_local_development_receptionist,
)
from common.pagination import StandardPagination

from .models import Notification
from .serializers import (
    MarkAllReadResponseSerializer,
    NotificationSerializer,
    UnreadCountSerializer,
)
from .services import mark_all_notifications_read, mark_notification_read


class NotificationDevModeMixin(ClinicalDevModeMixin):
    clinical_dev_requires_user = True

    @property
    def clinical_dev_mode(self):
        return (
            settings.DEBUG
            and self._local_development_request
            and settings.RECEPTIONIST_API_TEST_MODE
        )

    def get_development_user(self, request):
        if settings.RECEPTIONIST_API_TEST_MODE:
            return get_local_development_receptionist(request)
        return super().get_development_user(request)


class NotificationListAPIView(NotificationDevModeMixin, generics.ListAPIView):
    serializer_class = NotificationSerializer
    permission_classes = [IsActiveUser]
    pagination_class = StandardPagination
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ["is_read", "notification_type"]
    ordering_fields = ["created_at", "is_read", "id"]
    ordering = ["-created_at", "-id"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Notification.objects.none()
        return Notification.objects.filter(
            recipient=self.request.user,
        ).order_by("-created_at", "-id")


class NotificationUnreadCountAPIView(NotificationDevModeMixin, APIView):
    permission_classes = [IsActiveUser]
    serializer_class = UnreadCountSerializer

    @extend_schema(
        responses={200: UnreadCountSerializer},
        description="Return the unread notification count for the authenticated user.",
    )
    def get(self, request):
        count = Notification.objects.filter(
            recipient=request.user,
            is_read=False,
        ).count()
        return Response({"unread_count": count}, status=status.HTTP_200_OK)


class NotificationMarkReadAPIView(NotificationDevModeMixin, APIView):
    permission_classes = [IsActiveUser]
    serializer_class = NotificationSerializer

    def _mark_read(self, request, pk):
        notification = get_object_or_404(
            Notification,
            pk=pk,
            recipient=request.user,
        )
        updated = mark_notification_read(notification=notification)
        return Response(
            NotificationSerializer(updated).data,
            status=status.HTTP_200_OK,
        )

    @extend_schema(
        request=None,
        responses={200: NotificationSerializer},
        description="Mark a single notification belonging to the user as read.",
    )
    def post(self, request, pk):
        return self._mark_read(request, pk)

    @extend_schema(
        request=None,
        responses={200: NotificationSerializer},
        description="Mark a single notification belonging to the user as read.",
    )
    def patch(self, request, pk):
        return self._mark_read(request, pk)


class NotificationMarkAllReadAPIView(NotificationDevModeMixin, APIView):
    permission_classes = [IsActiveUser]
    serializer_class = MarkAllReadResponseSerializer

    @extend_schema(
        request=None,
        responses={200: MarkAllReadResponseSerializer},
        description="Mark all unread notifications for the authenticated user as read.",
    )
    def post(self, request):
        updated_count = mark_all_notifications_read(user=request.user)
        return Response(
            {"updated_count": updated_count, "unread_count": 0},
            status=status.HTTP_200_OK,
        )
