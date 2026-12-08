from django.db import models
from django.conf import settings
from django.core.validators import MinValueValidator
from django.core.exceptions import ValidationError
from django.utils import timezone


# Store doctor profile details
class Doctor(models.Model):

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="doctor_profile"
    )

    department = models.ForeignKey(
        "departments.Department",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="doctors",
    )

    specialization = models.CharField(
        max_length=150
    )

    qualification = models.CharField(
        max_length=200
    )

    experience_years = models.PositiveIntegerField(
        default=0
    )

    consultation_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)]
    )

    is_available = models.BooleanField(
        default=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:

        ordering = ["id"]

        constraints = [
            models.CheckConstraint(
                condition=models.Q(consultation_fee__gte=0),
                name="doctor_fee_non_negative"
            )
        ]

    def __str__(self):
        return f"Dr. {self.user.first_name} {self.user.last_name}"


# Store weekly working schedules
class DoctorSchedule(models.Model):

    class DayOfWeek(models.IntegerChoices):

        MONDAY = 0, "Monday"
        TUESDAY = 1, "Tuesday"
        WEDNESDAY = 2, "Wednesday"
        THURSDAY = 3, "Thursday"
        FRIDAY = 4, "Friday"
        SATURDAY = 5, "Saturday"
        SUNDAY = 6, "Sunday"

    doctor = models.ForeignKey(
        Doctor,
        on_delete=models.CASCADE,
        related_name="schedules"
    )

    day_of_week = models.PositiveSmallIntegerField(
        choices=DayOfWeek.choices
    )

    start_time = models.TimeField()

    end_time = models.TimeField()

    slot_duration = models.PositiveIntegerField(
        default=30,
        validators=[MinValueValidator(1)],
        help_text="Appointment duration in minutes"
    )

    is_active = models.BooleanField(
        default=True
    )

    class Meta:

        ordering = ["day_of_week", "start_time"]

        constraints = [

            # One schedule per doctor per day
            models.UniqueConstraint(
                fields=["doctor", "day_of_week"],
                name="unique_doctor_weekly_schedule"
            ),

            # End time must be after start time
            models.CheckConstraint(
                condition=models.Q(
                    end_time__gt=models.F("start_time")
                ),
                name="doctor_schedule_valid_time"
            ),

            # Slot duration must be positive
            models.CheckConstraint(
                condition=models.Q(slot_duration__gt=0),
                name="doctor_schedule_positive_duration"
            ),

            # Validate day of week
            models.CheckConstraint(
                condition=models.Q(
                    day_of_week__gte=0,
                    day_of_week__lte=6
                ),
                name="doctor_schedule_valid_day"
            )
        ]

    # Validate working hours and slot duration
    def clean(self):

        super().clean()

        if self.start_time and self.end_time:

            if self.end_time <= self.start_time:

                raise ValidationError({
                    "end_time":
                    "End time must be after start time."
                })

            start_minutes = (
                self.start_time.hour * 60
                + self.start_time.minute
                + self.start_time.second / 60
            )

            end_minutes = (
                self.end_time.hour * 60
                + self.end_time.minute
                + self.end_time.second / 60
            )

            working_minutes = end_minutes - start_minutes

            if (
                self.slot_duration is not None
                and self.slot_duration > working_minutes
            ):

                raise ValidationError({
                    "slot_duration":
                    "Slot duration cannot exceed working hours."
                })

    def __str__(self):

        return (
            f"{self.doctor} - "
            f"{self.get_day_of_week_display()}"
        )


# Store doctor leave details
class DoctorLeave(models.Model):

    doctor = models.ForeignKey(
        Doctor,
        on_delete=models.CASCADE,
        related_name="leaves"
    )

    leave_date = models.DateField()

    reason = models.TextField(
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:

        ordering = ["leave_date"]

        constraints = [

            # Prevent duplicate leave dates
            models.UniqueConstraint(
                fields=["doctor", "leave_date"],
                name="unique_doctor_leave_date"
            )
        ]

    # Validate leave date
    def clean(self):

        super().clean()

        if self.leave_date:

            if self.leave_date < timezone.localdate():

                raise ValidationError({
                    "leave_date":
                    "Leave date cannot be in the past."
                })

    def __str__(self):

        return f"{self.doctor} - {self.leave_date}"