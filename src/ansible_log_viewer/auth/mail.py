"""Sending email over SMTP: password reset links and invitations now, alerts later.

The connection is encrypted (implicit TLS, or STARTTLS) with the system's certificate checks;
plain SMTP is allowed only to a server on this machine. A password is never sent over a
connection that is not encrypted.
"""

# =============================================================================
# Imports
# =============================================================================

import smtplib
import ssl

from email.message import EmailMessage
from email.utils   import formatdate, make_msgid
from typing        import Any

from ansible_log_viewer.auth.identity import MethodUnavailable
from ansible_log_viewer.auth.settings import is_loopback_url


# =============================================================================
# Constants
# =============================================================================

TIMEOUT_S = 20


# =============================================================================
# Core Logic
# =============================================================================

def is_ready(settings: dict[str, Any]) -> bool:
    """Whether email is switched on and has somewhere to send from."""
    return bool(settings["enabled"] and settings["host"] and settings["sender"])


def send(settings: dict[str, Any], to: str, subject: str, text: str) -> None:
    """Send one plain-text email. Raises MethodUnavailable with a reason safe to show."""
    if not is_ready(settings):
        raise MethodUnavailable("Email is not set up; see Settings, Email.")
    message = EmailMessage()
    try:
        message["From"], message["To"], message["Subject"] = settings["sender"], to, subject
        message["Date"], message["Message-ID"] = formatdate(localtime=True), make_msgid()
        message.set_content(text)
    except ValueError as error:
        raise MethodUnavailable("The From address or recipient cannot be used in an email.") \
            from error
    host, port, security = settings["host"], settings["port"], settings["security"]
    context = ssl.create_default_context()
    try:
        if security == "tls":
            server: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=TIMEOUT_S,
                                                    context=context)
        else:
            server = smtplib.SMTP(host, port, timeout=TIMEOUT_S)
        with server:
            if security == "starttls":
                server.starttls(context=context)
            elif security == "none" and not is_loopback_url(f"smtp://{host}"):
                raise MethodUnavailable("Unencrypted email is only allowed to this machine.")
            if settings["username"]:
                server.login(settings["username"], settings["password"])
            server.send_message(message)
    except MethodUnavailable:
        raise
    except smtplib.SMTPAuthenticationError as error:
        raise MethodUnavailable("The email server refused the username or password.") from error
    except (smtplib.SMTPException, ssl.SSLError, OSError) as error:
        raise MethodUnavailable(f"The email could not be sent: {error}") from error
