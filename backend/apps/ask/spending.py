from datetime import timedelta

from django.conf import settings
from django.db.models import Sum
from django.utils import timezone

from config.errors import Problem

from .models import Turn, Usage


def record(user, kind: str, spent) -> None:
    Usage.objects.create(
        owner=user, kind=kind, model=spent.model, tokens_in=spent.tokens_in,
        tokens_out=spent.tokens_out, cost_usd=round(spent.cost, 6),
    )  # fmt: skip


def spent_this_month(user) -> float:
    start = timezone.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return float(user.usage.filter(created_at__gte=start).aggregate(total=Sum("cost_usd"))["total"] or 0)


def check_budget(user) -> None:
    if spent_this_month(user) >= settings.ASK_MONTHLY_CAP_USD:
        raise Problem("The monthly limit for Ask has been reached. It resets on the first.", "cap", 429)


def check_rate(user) -> None:
    since = timezone.now() - timedelta(hours=1)
    if Turn.objects.filter(book__owner=user, created_at__gte=since).count() >= settings.ASK_PER_HOUR:
        raise Problem("That is a lot of questions in one hour. Try again a little later.", "rate", 429)
