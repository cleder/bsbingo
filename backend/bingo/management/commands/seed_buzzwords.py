"""Idempotently seed a curated list of buzzwords so boards can be generated."""

from __future__ import annotations

from typing import Final, override

from django.core.management.base import BaseCommand
from django.db import connection, transaction

from bingo.domain import BOARD_WORD_COUNT
from bingo.models import Buzzword

# The initial curated pool shared by local development, e2e tests, and
# fresh deployments. Kept in code (not a fixture) so the command can
# add missing words to a partially populated database without duplicates.
INITIAL_BUZZWORDS: Final[tuple[str, ...]] = (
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
)

# A stable, arbitrary key for PostgreSQL's transaction-scoped advisory lock.
# Every seed run uses this key so overlapping runs cannot insert duplicates
# or calculate placeholder counts from stale snapshots.
_SEED_LOCK_ID: Final[int] = 0x425342494E47


def _acquire_seed_lock() -> None:
    """Wait until no other `seed_buzzwords` run holds the transaction lock."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [_SEED_LOCK_ID])


class Command(BaseCommand):
    """
    Ensure the curated buzzwords exist and at least `BOARD_WORD_COUNT` are active.

    On a fresh database this creates the whole curated `INITIAL_BUZZWORDS`
    list. Real deployments can still edit or add buzzwords through the
    admin; rerunning the command only adds curated words that are missing,
    even when enough active legacy rows already exist. Placeholders are
    added only if inactive curated rows leave the active pool too small.
    """

    help = __doc__

    @override
    def handle(self, *args: object, **options: object) -> None:
        """Add missing curated words and top up active placeholders if needed."""
        with transaction.atomic():
            _acquire_seed_lock()

            active_count = Buzzword.objects.filter(active=True).count()
            known_texts = set(Buzzword.objects.values_list("text", flat=True))
            new_words = [
                Buzzword(text=text, active=True)
                for text in INITIAL_BUZZWORDS
                if text not in known_texts
            ]
            known_texts.update(INITIAL_BUZZWORDS)

            # Fallback: every curated word may already exist but be inactive,
            # so top up with placeholders to keep the database joinable.
            candidate = 0
            while active_count + len(new_words) < BOARD_WORD_COUNT:
                text = f"buzzword-{candidate}"
                candidate += 1
                if text in known_texts:
                    continue
                new_words.append(Buzzword(text=text, active=True))

            if not new_words:
                self.stdout.write(
                    f"Already have {active_count} active buzzwords; nothing to do.",
                )
                return

            Buzzword.objects.bulk_create(new_words)
            self.stdout.write(f"Created {len(new_words)} active buzzwords.")
