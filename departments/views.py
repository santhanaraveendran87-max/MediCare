from rest_framework import generics
from rest_framework.permissions import IsAuthenticated

from accounts.permissions import IsAdminStaff
from accounts.services.audit import log_audit_event

from .models import Department
from .serializers import DepartmentSerializer


class DepartmentListCreateView(generics.ListCreateAPIView):
    queryset = Department.objects.all()
    serializer_class = DepartmentSerializer
    permission_classes = [IsAuthenticated, IsAdminStaff]

    def perform_create(self, serializer):
        department = serializer.save()
        log_audit_event(
            actor=self.request.user,
            action="department_created",
            instance=department,
            request=self.request,
        )


class DepartmentDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Department.objects.all()
    serializer_class = DepartmentSerializer
    permission_classes = [IsAuthenticated, IsAdminStaff]

    def perform_update(self, serializer):
        department = serializer.save()
        fields = sorted(serializer.validated_data.keys())
        log_audit_event(
            actor=self.request.user,
            action="department_updated",
            instance=department,
            request=self.request,
            description=f"Updated department fields: {', '.join(fields)}",
        )

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=["is_active", "updated_at"])
        log_audit_event(
            actor=self.request.user,
            action="department_deactivated",
            instance=instance,
            request=self.request,
        )
