from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class EmailVerification(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="email_verification",
        verbose_name=_("User"),
    )
    is_verified = models.BooleanField(_("Email verified"), default=False)
    verified_at = models.DateTimeField(_("Verified at"), null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _("Email Verification")
        verbose_name_plural = _("Email Verifications")

    def __str__(self):
        status = _("Verified") if self.is_verified else _("Pending")
        return f"{self.user.username} ({status})"
