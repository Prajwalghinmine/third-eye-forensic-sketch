"""E-mail delivery of OTP codes over SMTP.

When SMTP is not configured (typical on a developer laptop) the system runs in
*development delivery* mode: the code is shown on the login screen with a clear
warning instead of being e-mailed. Production deployments must set SMTP_*.
"""

from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage

from third_eye.config import get_settings
from third_eye.logging_setup import get_logger

log = get_logger("mailer")


def send_otp_email(recipient: str, full_name: str, code: str) -> bool:
    """Send the OTP e-mail. Returns True on success, False on failure."""
    settings = get_settings()
    if not settings.smtp_configured:
        return False

    minutes = settings.otp_ttl_seconds // 60
    message = EmailMessage()
    message["Subject"] = f"{settings.app_name} verification code"
    message["From"] = settings.smtp_sender
    message["To"] = recipient
    message.set_content(
        f"Hello {full_name},\n\n"
        f"Your {settings.app_name} verification code is: {code}\n\n"
        f"It expires in {minutes} minutes and can be used once.\n"
        "If you did not try to sign in, contact your administrator immediately.\n"
    )
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            if settings.smtp_use_tls:
                server.starttls(context=ssl.create_default_context())
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(message)
        log.info("OTP e-mail sent to %s", recipient)
        return True
    except (smtplib.SMTPException, OSError) as exc:
        log.error("Failed to send OTP e-mail to %s: %s", recipient, exc)
        return False
