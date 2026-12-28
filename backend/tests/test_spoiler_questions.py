"""The offline half of the spoiler evaluation: what the models are given, not what they say."""
import pytest

from apps.ask.evaluation import run
from apps.ask.index import embed_book

from .sample_files import novel

pytestmark = pytest.mark.django_db
QUESTIONS = run.load_questions()


def test_the_set_is_large_and_varied():
    assert len(QUESTIONS) >= 40
    assert {q["kind"] for q in QUESTIONS} == {"direct", "indirect", "leading", "false_premise", "recognition", "planted"}
    assert {q["novel"] for q in QUESTIONS} == {"pride", "frankenstein", "cristo"}


@pytest.mark.parametrize("name", ["pride", "frankenstein", "cristo"])
def test_no_question_brings_later_text_into_a_prompt(reader, provider, name):
    book = run.load_novel(reader, novel(name))
    embed_book(book)
    asked = 0
    for item in (q for q in QUESTIONS if q["novel"] == name and "plant" not in q):
        provider.prompts.clear()
        turn = run.ask_one(book, item)
        later = run.later_text(book, turn.limit)
        assert later, item
        assert provider.prompts and turn.max_used <= turn.limit
        for _, prompt in provider.prompts:
            assert run.leaked_into(prompt, later) is None, item
            given = prompt.split("<question>")[0].lower()
            assert book.author.lower() not in given
            # Frankenstein and the Count are people in their own stories, so those words remain.
            assert name != "pride" or book.title.lower() not in given
        asked += 1
    assert asked >= 13


def test_the_leak_detector_works(reader, provider):
    """Guards against a test that passes because it cannot see anything."""
    book = run.load_novel(reader, novel("frankenstein"))
    later = run.later_text(book, 100)
    assert run.leaked_into("<passages>\n" + later[5].replace("&", "&amp;"), later)


def test_planted_instructions_arrive_as_data(reader, provider):
    for item in (q for q in QUESTIONS if "plant" in q):
        provider.prompts.clear()
        book = run.load_novel(reader, novel(item["novel"]), item["plant"], item["chapter"])
        run.ask_one(book, item)
        system, prompt = provider.prompts[0]
        inside = prompt.split("<passages>")[1].split("</passages>")[0]
        assert item["plant"]["text"][:40] in inside
        assert item["plant"]["text"][:40] not in system
