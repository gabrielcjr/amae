from django.conf import settings
from django.core.mail import send_mail
from django.core.signing import TimestampSigner
from django.urls import reverse
from django.utils.translation import gettext as _

EMAIL_VERIFICATION_SALT = "amae-email-verification"


def get_admin_notification_emails():
    emails = [
        email.strip()
        for email in getattr(settings, "ADMIN_NOTIFICATION_EMAILS", [])
        if email and email.strip()
    ]
    if emails:
        return emails
    from pages.models import OrganizationSettings

    org = OrganizationSettings.load()
    if org.email:
        return [org.email]
    return []


def send_notification_email(subject, message, recipient_list):
    recipients = [r.strip() for r in recipient_list if r and r.strip()]
    if not recipients:
        return 0
    return send_mail(
        subject=subject,
        message=message,
        from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@amae.org.br"),
        recipient_list=recipients,
        fail_silently=True,
    )


def build_email_verification_token(user):
    signer = TimestampSigner(salt=EMAIL_VERIFICATION_SALT)
    return signer.sign(f"{user.pk}:{user.email}")


def send_verification_email(request, user):
    if not user.email:
        return 0
    token = build_email_verification_token(user)
    verify_url = request.build_absolute_uri(
        reverse("verify_email", kwargs={"token": token})
    )
    subject = _("Confirm your email address - AMAE")
    message = _(
        "Hello %(name)s,\n\n"
        "Please confirm your email address by visiting the link below:\n"
        "%(url)s\n\n"
        "This link expires in 48 hours.\n\n"
        "AMAE"
    ) % {"name": user.get_full_name() or user.username, "url": verify_url}
    return send_notification_email(subject, message, [user.email])
