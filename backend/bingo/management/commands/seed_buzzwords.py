"""Idempotently seed a curated list of buzzwords so boards can be generated."""

from __future__ import annotations

from typing import Final, override

from django.core.management.base import BaseCommand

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


class Command(BaseCommand):
    """
    Ensure at least `BOARD_WORD_COUNT` active buzzwords exist.

    On a fresh database this creates the whole curated `INITIAL_BUZZWORDS`
    list. Real deployments can still edit or add buzzwords through the
    admin; rerunning the command only adds curated words that are missing.
    """

    help = __doc__

    @override
    def handle(self, *args: object, **options: object) -> None:
        """Create buzzwords until the active pool is large enough."""
        active_count = Buzzword.objects.filter(active=True).count()
        if active_count >= BOARD_WORD_COUNT:
            self.stdout.write(
                f"Already have {active_count} active buzzwords; nothing to do.",
            )
            return

        existing_texts = set(Buzzword.objects.values_list("text", flat=True))
        new_words: list[Buzzword] = []

        for text in INITIAL_BUZZWORDS:
            if text in existing_texts:
                continue
            new_words.append(Buzzword(text=text, active=True))
            existing_texts.add(text)

        # Fallback: every curated word may already exist but be inactive,
        # so top up with placeholders to keep the database joinable.
        candidate = 0
        while active_count + len(new_words) < BOARD_WORD_COUNT:
            text = f"buzzword-{candidate}"
            candidate += 1
            if text in existing_texts:
                continue
            new_words.append(Buzzword(text=text, active=True))
            existing_texts.add(text)

        Buzzword.objects.bulk_create(new_words)
        self.stdout.write(f"Created {len(new_words)} active buzzwords.")
