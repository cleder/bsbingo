"""Integration tests for the `seed_buzzwords` management command."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from typing import TYPE_CHECKING

import pytest
from bingo.domain import BOARD_WORD_COUNT
from bingo.models import Buzzword
from django.core.management import call_command
from django.db import close_old_connections, connection

if TYPE_CHECKING:
    from concurrent.futures import Future
    from datetime import datetime
    from uuid import UUID

EXPECTED_CURATED_WORDS = frozenset(
    {
        "Action item",
        "Agile",
        "AI",
        "Alignment",
        "API",
        "Bandwidth",
        "Best practice",
        "Big data",
        "Blockchain",
        "Blue-sky thinking",
        "Circle back",
        "Cloud",
        "Core competency",
        "Deep dive",
        "Disrupt",
        "Drill down",
        "Ecosystem",
        "Elevator pitch",
        "Empower",
        "Game changer",
        "Growth hacking",
        "Holistic",
        "Ideation",
        "KPI",
        "Leverage",
        "Low-hanging fruit",
        "Mission critical",
        "Move the needle",
        "MVP",
        "Next level",
        "North star",
        "On the same page",
        "Paradigm shift",
        "Pivot",
        "Quick win",
        "Reach out",
        "ROI",
        "Run it up the flagpole",
        "Scalable",
        "Seamless",
        "Skin in the game",
        "Stakeholder",
        "Streamline",
        "Synergy",
        "Take offline",
        "Thought leader",
        "Touch base",
        "Upskilling",
        "Value add",
        "Win-win",
    },
)


def _buzzword_state() -> list[tuple[UUID, str, bool, datetime]]:
    """Return every stored field for each buzzword in a stable order."""
    return [
        (word.id, word.text, word.active, word.created_at)
        for word in Buzzword.objects.order_by("id")
    ]


def _wait_for_waiting_advisory_lock(second_run: Future[None]) -> None:
    """Wait until the second seed run blocks on the advisory lock."""
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if second_run.done():
            second_run.result()
            pytest.fail("Second seed run finished before the lock was released.")
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM pg_locks "
                "WHERE locktype = 'advisory' AND NOT granted",
            )
            row = cursor.fetchone()
        if row is not None and row[0] > 0:
            return
        time.sleep(0.01)
    pytest.fail("Second seed run did not wait for the advisory lock.")


@pytest.mark.django_db
def test_seed_buzzwords_creates_curated_active_buzzwords() -> None:
    out = StringIO()

    call_command("seed_buzzwords", stdout=out)

    texts = set(Buzzword.objects.values_list("text", flat=True))
    assert texts == EXPECTED_CURATED_WORDS
    assert Buzzword.objects.filter(active=True).count() == len(EXPECTED_CURATED_WORDS)
    assert (
        out.getvalue() == f"Created {len(EXPECTED_CURATED_WORDS)} active buzzwords.\n"
    )


@pytest.mark.django_db
def test_seed_buzzwords_is_idempotent() -> None:
    call_command("seed_buzzwords", stdout=StringIO())
    before = _buzzword_state()

    out = StringIO()
    call_command("seed_buzzwords", stdout=out)

    assert _buzzword_state() == before
    assert out.getvalue() == (
        f"Already have {len(EXPECTED_CURATED_WORDS)} active buzzwords; nothing to do.\n"
    )


@pytest.mark.django_db
def test_seed_buzzwords_preserves_existing_words_and_seeds_the_rest() -> None:
    Buzzword.objects.create(text="Existing word")

    out = StringIO()
    call_command("seed_buzzwords", stdout=out)

    texts = set(Buzzword.objects.values_list("text", flat=True))
    assert texts == {*EXPECTED_CURATED_WORDS, "Existing word"}
    assert (
        set(Buzzword.objects.filter(active=True).values_list("text", flat=True))
        == texts
    )
    assert (
        out.getvalue() == f"Created {len(EXPECTED_CURATED_WORDS)} active buzzwords.\n"
    )


@pytest.mark.django_db
def test_seed_buzzwords_adds_missing_curated_words_to_full_placeholder_pool() -> None:
    legacy_texts = tuple(f"buzzword-{i}" for i in range(BOARD_WORD_COUNT))
    Buzzword.objects.bulk_create([Buzzword(text=text) for text in legacy_texts])

    out = StringIO()
    call_command("seed_buzzwords", stdout=out)

    texts = set(Buzzword.objects.values_list("text", flat=True))
    assert texts == {*EXPECTED_CURATED_WORDS, *legacy_texts}
    assert (
        set(Buzzword.objects.filter(active=True).values_list("text", flat=True))
        == texts
    )
    assert (
        out.getvalue() == f"Created {len(EXPECTED_CURATED_WORDS)} active buzzwords.\n"
    )


@pytest.mark.django_db
def test_seed_buzzwords_adds_placeholders_when_curated_are_inactive() -> None:
    Buzzword.objects.bulk_create(
        [Buzzword(text=text, active=False) for text in EXPECTED_CURATED_WORDS],
    )

    out = StringIO()
    call_command("seed_buzzwords", stdout=out)

    active_texts = set(
        Buzzword.objects.filter(active=True).values_list("text", flat=True),
    )
    expected_placeholders = {f"buzzword-{i}" for i in range(BOARD_WORD_COUNT)}
    assert active_texts == expected_placeholders
    assert (
        set(Buzzword.objects.filter(active=False).values_list("text", flat=True))
        == EXPECTED_CURATED_WORDS
    )
    assert out.getvalue() == f"Created {BOARD_WORD_COUNT} active buzzwords.\n"


@pytest.mark.django_db
def test_seed_buzzwords_skips_existing_placeholder_names() -> None:
    Buzzword.objects.bulk_create(
        [
            *[Buzzword(text=text, active=False) for text in EXPECTED_CURATED_WORDS],
            Buzzword(text="buzzword-0", active=True),
            Buzzword(text="buzzword-1", active=False),
        ],
    )

    out = StringIO()
    call_command("seed_buzzwords", stdout=out)

    active_texts = set(
        Buzzword.objects.filter(active=True).values_list("text", flat=True),
    )
    assert active_texts == {
        "buzzword-0",
        *(f"buzzword-{i}" for i in range(2, BOARD_WORD_COUNT + 1)),
    }
    assert set(
        Buzzword.objects.filter(active=False).values_list("text", flat=True)
    ) == {
        *EXPECTED_CURATED_WORDS,
        "buzzword-1",
    }
    assert out.getvalue() == f"Created {BOARD_WORD_COUNT - 1} active buzzwords.\n"


@pytest.mark.django_db(transaction=True)
def test_seed_buzzwords_serializes_overlapping_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first_call_entered = threading.Event()
    release_first_call = threading.Event()
    real_bulk_create = Buzzword.objects.bulk_create

    def paused_bulk_create(objs: list[Buzzword]) -> list[Buzzword]:
        if not first_call_entered.is_set():
            first_call_entered.set()
            release_first_call.wait(timeout=10)
        return real_bulk_create(objs)

    monkeypatch.setattr(Buzzword.objects, "bulk_create", paused_bulk_create)

    def run_seed(stdout: StringIO) -> None:
        close_old_connections()
        try:
            call_command("seed_buzzwords", stdout=stdout)
        finally:
            connection.close()

    first_output = StringIO()
    second_output = StringIO()
    with ThreadPoolExecutor(max_workers=2) as executor:
        first_run = executor.submit(run_seed, first_output)
        try:
            assert first_call_entered.wait(timeout=5)
            second_run = executor.submit(run_seed, second_output)
            _wait_for_waiting_advisory_lock(second_run)
        finally:
            release_first_call.set()
        first_run.result(timeout=5)
        second_run.result(timeout=5)

    assert (
        set(Buzzword.objects.values_list("text", flat=True)) == EXPECTED_CURATED_WORDS
    )
    assert Buzzword.objects.count() == len(EXPECTED_CURATED_WORDS)
    assert (
        first_output.getvalue()
        == f"Created {len(EXPECTED_CURATED_WORDS)} active buzzwords.\n"
    )
    assert second_output.getvalue() == (
        f"Already have {len(EXPECTED_CURATED_WORDS)} active buzzwords; nothing to do.\n"
    )
