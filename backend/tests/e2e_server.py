"""The real application with one change: a stand in for the paid models. Used by the browser tests.

    python -m tests.e2e_server 8000
"""
import os
import re
import sys

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

from config.wsgi import application  # noqa: E402  (loads the app registry, so it comes first)

# isort: split
from apps.ask import answers, notes, retrieval, views  # noqa: E402
from tests.fake_provider import FakeProvider  # noqa: E402


class StandIn(FakeProvider):
    can_embed = False

    def reply(self, schema, prompt):
        if "answerable" in schema["properties"]:
            question = prompt.split("<question>")[1].lower()
            passages = re.findall(r"\[([0-9a-f]{12})\] ([^\n]+)", prompt.split("<question>")[0])
            words = [w for w in re.findall(r"[a-z]{4,}", question) if w not in {"what", "does", "about", "with", "question"}]
            for bid, text in passages:
                if words and all(w in text.lower() for w in words):
                    return {"answerable": True, "sentences": [{"text": text.split(". ")[0][:160].rstrip(".") + ".", "ids": [bid]}]}
            return {"answerable": False, "sentences": []}
        return super().reply(schema, prompt)


stand_in = StandIn()
for module in (answers, notes, retrieval, views):
    module.get_provider = lambda: stand_in

if __name__ == "__main__":
    from django.core.servers.basehttp import run

    run("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 8000, application, threading=True)
