from django.db import models

from scheduling.models import Appointment


class NotificationLog(models.Model):
    class Kind(models.TextChoices):
        CONFIRMATION = "confirmation", "Confirmation"
        REMINDER_24H = "reminder_24h", "24-hour reminder"
        REMINDER_2H = "reminder_2h", "2-hour reminder"
        CANCELLATION = "cancellation", "Cancellation"

    class Channel(models.TextChoices):
        EMAIL = "email", "Email"

    appointment = models.ForeignKey(Appointment, on_delete=models.PROTECT, related_name="notifications")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    channel = models.CharField(max_length=10, choices=Channel.choices, default=Channel.EMAIL)
    recipient = models.CharField(max_length=254)
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["appointment", "kind", "channel"], name="unique_notification_per_appointment"
            ),
        ]