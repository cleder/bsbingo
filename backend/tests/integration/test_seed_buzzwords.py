"""Integration tests for the `seed_buzzwords` management command."""

from __future__ import annotations

from io import StringIO

import pytest
from bingo.domain import BOARD_WORD_COUNT
from bingo.management.commands.seed_buzzwords import INITIAL_BUZZWORDS
from bingo.models import Buzzword
from django.core.management import call_command


@pytest.mark.django_db
def test_seed_buzzwords_creates_curated_active_buzzwords() -> None:
    call_command("seed_buzzwords", stdout=StringIO())

    texts = set(Buzzword.objects.values_list("text", flat=True))
    assert texts == set(INITIAL_BUZZWORDS)
    assert Buzzword.objects.filter(active=True).count() == len(INITIAL_BUZZWORDS)


@pytest.mark.django_db
def test_seed_buzzwords_is_idempotent() -> None:
    call_command("seed_buzzwords", stdout=StringIO())
    count = Buzzword.objects.count()

    out = StringIO()
    call_command("seed_buzzwords", stdout=out)

    assert Buzzword.objects.count() == count
    assert "nothing to do" in out.getvalue()


@pytest.mark.django_db
def test_seed_buzzwords_preserves_existing_words_and_seeds_the_rest() -> None:
    Buzzword.objects.create(text="Existing word")

    call_command("seed_buzzwords", stdout=StringIO())

    texts = set(Buzzword.objects.values_list("text", flat=True))
    assert texts == {*INITIAL_BUZZWORDS, "Existing word"}


@pytest.mark.django_db
def test_seed_buzzwords_adds_placeholders_when_curated_are_inactive() -> None:
    Buzzword.objects.bulk_create(
        [Buzzword(text=text, active=False) for text in INITIAL_BUZZWORDS],
    )

    call_command("seed_buzzwords", stdout=StringIO())

    assert Buzzword.objects.filter(active=True).count() == BOARD_WORD_COUNT
