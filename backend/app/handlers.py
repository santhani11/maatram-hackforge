"""Event handlers used by background workers."""
import logging

from sqlalchemy import select

from .models import EmailLog
from .utils import utcnow

log = logging.getLogger("hackforge.email")

TEMPLATES = {
    "application.submitted": ("submitted", "We received your application",
                              "Hi {name}, your application is submitted. We will email you when the review moves forward."),
    "application.shortlisted": ("shortlisted", "You have been shortlisted",
                                "Hi {name}, good news: you have been shortlisted."),
    "application.selected": ("selected", "Welcome to Maatram",
                             "Hi {name}, congratulations, you have been selected."),
    "application.rejected": ("rejected", "Your application result",
                             "Hi {name}, thank you for applying. We are not able to offer you a place this time."),
}


def log_sender(to, subject, body):
    """Stand-in for a real mail server: writes the email to the log. Swap in SMTP here."""
    log.info("EMAIL to=%s subject=%s", to, subject)


def make_notifier(sender=log_sender):
    def handle(db, event):
        """Returns True if an email was sent, False if it was a duplicate, None if not relevant."""
        spec = TEMPLATES.get(event.event_type)
        payload = event.payload or {}
        email = payload.get("email")
        if spec is None or not email:
            return None
        kind, subject, body = spec
        already = db.execute(
            select(EmailLog.id).where(EmailLog.event_id == event.event_id, EmailLog.kind == kind)
        ).first()
        if already:
            return False
        db.add(EmailLog(event_id=event.event_id, kind=kind, to_email=email,
                        subject=subject, sent_at=utcnow()))
        db.flush()
        # Sent before the surrounding commit: if sending fails, the log row rolls back and
        # the event is retried. (A crash between send and commit could repeat one email.)
        sender(email, subject, body.format(name=payload.get("name", "there")))
        return True
    return handle


notifier = make_notifier()
CONSUMERS = {"notifier": notifier}
