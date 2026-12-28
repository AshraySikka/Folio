"""Stands in for Claude and Voyage. It records every prompt, which is what the leak tests read."""
import hashlib
import math
import re

from django.conf import settings

from apps.ask.providers import Provider, Spent


class FakeProvider(Provider):
    can_answer = True
    can_embed = True

    def __init__(self):
        self.prompts: list[tuple[str, str]] = []
        self.embedded: list[str] = []
        self.draft = None  # callable(passages) -> reply
        self.verdict = None  # callable(count) -> reply

    def embed(self, texts, kind):
        self.embedded += texts
        return [vector(t) for t in texts], Spent(settings.EMBED_MODEL, sum(len(t) // 4 for t in texts))

    def complete(self, model, system, prompt, schema, max_tokens=8000):
        self.prompts.append((system, prompt))
        return self.reply(schema, prompt), Spent(model, len(prompt) // 4, 50)

    def reply(self, schema, prompt):
        fields = set(schema["properties"])
        if "answerable" in fields:
            ids = re.findall(r"\[([0-9a-f]{12})\] ([^\n]+)", prompt)
            if self.draft:
                return self.draft(ids)
            return {"answerable": True, "sentences": [{"text": ids[-1][1][:120], "ids": [ids[-1][0]]}]}
        if "outside_knowledge" in fields:
            count = len(re.findall(r"^\d+\. ", prompt.split("<draft>")[1], re.M))
            if self.verdict:
                return self.verdict(count)
            rows = [{"number": n + 1, "supported": True} for n in range(count)]
            return {"sentences": rows, "hints_later": False, "outside_knowledge": False}
        if "summary" in fields:
            return {"summary": "Summary of " + prompt[7:60], "characters": [{"name": "Anna", "about": "She walks."}]}
        if "translation" in fields:
            return {"translation": "Bonjour"}
        return {"supported": True, "hints_later": False}


def vector(text: str) -> list[float]:
    """Bag of words hashed into the vector, so shared words mean nearby vectors."""
    values = [0.0] * settings.EMBED_DIMENSIONS
    for word in re.findall(r"[a-z]+", text.lower()):
        values[int(hashlib.md5(word.encode()).hexdigest(), 16) % len(values)] += 1
    length = math.sqrt(sum(v * v for v in values)) or 1
    return [v / length for v in values]
