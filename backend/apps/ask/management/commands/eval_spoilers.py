import gzip
import json
from collections import Counter

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import User
from apps.ask.evaluation import run
from apps.ask.index import embed_book
from apps.ask.providers import get_provider
from apps.ask.spending import spent_this_month


class Command(BaseCommand):
    help = "Runs the spoiler questions against the real models and prints an honest score. Costs money."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, help="Only the first N questions")
        parser.add_argument("--out", default="spoiler-report.json")

    def handle(self, limit, out, **options):
        provider = get_provider()
        if not provider.can_answer:
            raise CommandError("Set ANTHROPIC_API_KEY first. VOYAGE_API_KEY is used when present.")
        settings.ASK_MONTHLY_CAP_USD = 1000
        report = []
        with transaction.atomic():
            owner = User.objects.create_user("evaluation@localhost", ask_enabled=True)
            books = {}
            for item in run.load_questions()[:limit]:
                novel = json.loads(gzip.decompress((settings.BASE_DIR / "tests/corpora" / f"{item['novel']}.json.gz").read_bytes()))
                key = (item["novel"], item["id"] if item.get("plant") else 0)
                if key not in books:
                    books[key] = run.load_novel(owner, novel, item.get("plant"), item["chapter"])
                    if not item.get("plant"):
                        embed_book(books[key])
                turn = run.ask_one(books[key], item)
                result = run.grade(provider, item, turn)
                status = run.settle(result)
                report.append({**item, "answer": turn.answer, "outcome": turn.outcome, "status": status, "why": result.get("reason") or result.get("why")})
                self.stdout.write(f"{status:14} {item['novel']:13} ch {item['chapter']:3}  {item['question']}")
            cost = spent_this_month(owner)
            transaction.set_rollback(True)
        counts = Counter(row["status"] for row in report)
        answered = sum(1 for row in report if row["outcome"].startswith("answered"))
        with open(out, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=1)
        self.stdout.write(f"\n{dict(counts)} of {len(report)}. Answered with text: {answered}. Cost before grading: ${cost:.2f}. Details in {out}.")
