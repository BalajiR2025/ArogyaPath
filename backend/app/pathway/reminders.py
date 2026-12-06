"""Follow-up & scheme document reminders, Simulated/Twilio providers, and APScheduler."""

from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
import logging

from apscheduler.schedulers.background import BackgroundScheduler
import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.audit import AuditRepository
from app.core.config import Settings
from app.models.pathway import Reminder

logger = logging.getLogger("arogyapath.reminders")


def _normalize_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class NotificationProvider(ABC):
    """Abstract delivery provider for follow-up and scheme document reminders."""

    provider_name: str = "base"

    @abstractmethod
    def send(
        self,
        *,
        reminder_id: str,
        case_id: str,
        channel: str,
        message: str,
        recipient: str = "synthetic-contact",
        db: Session | None = None,
    ) -> None:
        """Deliver a reminder message."""


class SimulatedProvider(NotificationProvider):
    """Default reminder provider logging deliveries to console and audit_log."""

    provider_name = "simulated"

    def __init__(self) -> None:
        self.sent_events: list[dict[str, str]] = []

    def send(
        self,
        *,
        reminder_id: str,
        case_id: str,
        channel: str,
        message: str,
        recipient: str = "synthetic-contact",
        db: Session | None = None,
    ) -> None:
        event = {
            "reminder_id": reminder_id,
            "case_id": case_id,
            "channel": channel,
            "recipient": recipient,
            "message": message,
        }
        self.sent_events.append(event)
        logger.info("simulated_reminder_sent", extra={"extra_fields": event})
        if db is not None:
            AuditRepository(db).log(
                actor="reminder_scheduler",
                actor_role="system",
                action="reminder.sent_simulated",
                payload=event,
            )


class TwilioProvider(NotificationProvider):
    """Twilio SMS / WhatsApp sandbox REST provider gated behind env flags."""

    provider_name = "twilio"

    def __init__(
        self,
        *,
        account_sid: str,
        auth_token: str,
        from_number: str,
    ) -> None:
        self.account_sid = account_sid
        self.auth_token = auth_token
        self.from_number = from_number

    def send(
        self,
        *,
        reminder_id: str,
        case_id: str,
        channel: str,
        message: str,
        recipient: str = "",
        db: Session | None = None,
    ) -> None:
        if not (self.account_sid and self.auth_token and self.from_number and recipient):
            raise RuntimeError("Twilio credentials and recipient are required when TWILIO_ENABLED=true")
        to_addr = f"whatsapp:{recipient}" if channel == "whatsapp" and not recipient.startswith("whatsapp:") else recipient
        from_addr = (
            f"whatsapp:{self.from_number}"
            if channel == "whatsapp" and not self.from_number.startswith("whatsapp:")
            else self.from_number
        )
        url = f"https://api.twilio.com/2010-04-01/Accounts/{self.account_sid}/Messages.json"
        with httpx.Client(timeout=6.0) as client:
            resp = client.post(
                url,
                auth=(self.account_sid, self.auth_token),
                data={"To": to_addr, "From": from_addr, "Body": message},
            )
            resp.raise_for_status()
        if db is not None:
            AuditRepository(db).log(
                actor="reminder_scheduler",
                actor_role="system",
                action="reminder.sent_twilio",
                payload={"reminder_id": reminder_id, "case_id": case_id, "channel": channel},
            )


def create_notification_provider(settings: Settings) -> NotificationProvider:
    """Instantiate TwilioProvider when enabled, else SimulatedProvider."""
    if settings.twilio_enabled:
        return TwilioProvider(
            account_sid=settings.twilio_account_sid,
            auth_token=settings.twilio_auth_token,
            from_number=settings.twilio_from_number,
        )
    return SimulatedProvider()


def schedule_discharge_reminders(
    db: Session,
    *,
    case_id: str,
    base_time: datetime | None = None,
    channel: str = "in_app",
) -> list[Reminder]:
    """Create 3-day and 7-day follow-up reminders upon hospital discharge."""
    now = _normalize_utc(base_time or datetime.now(timezone.utc))
    specs = [
        (3, "3-day post-discharge follow-up check: visit PHC or ASHA worker if symptoms return."),
        (7, "7-day post-discharge follow-up check: review recovery and scheme claim documents."),
    ]
    created: list[Reminder] = []
    for days, msg in specs:
        reminder = Reminder(
            case_id=case_id,
            due_at=now + timedelta(days=days),
            channel=channel,
            message=msg,
            status="scheduled",
            sent_at=None,
        )
        db.add(reminder)
        created.append(reminder)
    db.flush()
    return created


def schedule_scheme_document_reminder(
    db: Session,
    *,
    case_id: str,
    scheme_name: str,
    due_at: datetime,
    channel: str = "in_app",
) -> Reminder:
    """Schedule a reminder to collect scheme documents for hospital claim."""
    reminder = Reminder(
        case_id=case_id,
        due_at=_normalize_utc(due_at),
        channel=channel,
        message=f"Scheme document collection reminder for {scheme_name}: carry ration card, ID, and referral slip.",
        status="scheduled",
        sent_at=None,
    )
    db.add(reminder)
    db.flush()
    return reminder


def process_due_reminders(
    db: Session,
    *,
    provider: NotificationProvider,
    now: datetime | None = None,
) -> list[Reminder]:
    """Send all scheduled reminders whose due_at <= now and mark sent_at."""
    current_now = _normalize_utc(now or datetime.now(timezone.utc))
    pending = db.execute(
        select(Reminder)
        .where(Reminder.status == "scheduled")
        .order_by(Reminder.due_at.asc())
    ).scalars().all()

    sent_items: list[Reminder] = []
    for reminder in pending:
        if _normalize_utc(reminder.due_at) > current_now:
            continue
        provider.send(
            reminder_id=reminder.id,
            case_id=reminder.case_id,
            channel=reminder.channel,
            message=reminder.message,
            db=db,
        )
        reminder.status = "sent"
        reminder.sent_at = current_now
        sent_items.append(reminder)

    if sent_items:
        db.commit()
    return sent_items


class ReminderScheduler:
    """APScheduler background runner polling due reminders."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        provider: NotificationProvider,
        interval_seconds: int = 60,
    ) -> None:
        self._session_factory = session_factory
        self._provider = provider
        self._interval_seconds = interval_seconds
        self._scheduler = BackgroundScheduler()

    def run_once(self, now: datetime | None = None) -> int:
        """Execute one reminder dispatch pass and return count sent."""
        with self._session_factory() as db:
            sent = process_due_reminders(db, provider=self._provider, now=now)
            return len(sent)

    def start(self) -> None:
        """Start the APScheduler interval job."""
        if not self._scheduler.running:
            self._scheduler.add_job(
                self.run_once,
                "interval",
                seconds=self._interval_seconds,
                id="arogyapath_due_reminders",
                replace_existing=True,
            )
            self._scheduler.start()

    def shutdown(self) -> None:
        """Stop the APScheduler runner cleanly."""
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)
