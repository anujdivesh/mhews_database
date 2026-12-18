"""Load posts from a Sprout CSV export (made by sprout_posts_text.sh).

Each post is auto-tagged; posts whose classification (Hazard or Impact) is detected are
approved straight into Posts, the rest wait in the review queue.

    python manage.py import_sprout_csv /path/to/posts.csv

Posts already harvested (same source and Sprout guid) are skipped, including ones
already approved or rejected.
"""

import csv
import datetime as dt

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from harvest.models import HarvestedPost
from media_type.models import MediaType
from source.models import Source

NETWORK_SOURCE = {"FACEBOOK": "Facebook", "WWW": "Website"}


def as_int(value):
    return int(value) if (value or "").strip().isdigit() else None


class Command(BaseCommand):
    help = "Queue posts from a Sprout CSV export for review and auto-tag them."

    def add_arguments(self, parser):
        parser.add_argument("csv_path")

    @transaction.atomic
    def handle(self, csv_path, **options):
        try:
            with open(csv_path, encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
        except OSError as e:
            raise CommandError(e)

        text_type = MediaType.objects.get(code="text")
        approved = queued = existing = skipped = 0
        for row in rows:
            source_name = NETWORK_SOURCE.get(row.get("network", "").upper())
            if not source_name or not row.get("guid"):
                skipped += 1
                continue
            source, _ = Source.objects.get_or_create(name=source_name)
            if HarvestedPost.objects.filter(source=source, external_id=row["guid"]).exists():
                existing += 1
                continue
            item = HarvestedPost.objects.create(
                source=source,
                external_id=row["guid"],
                url=row.get("link", ""),
                author=row.get("author", ""),
                kind=HarvestedPost.Kind.COMMENT if row.get("type") == "comment" else HarvestedPost.Kind.POST,
                media_type=text_type,  # Facebook is harvested as text only
                text=row.get("text", ""),
                published_at=dt.datetime.strptime(row["created_utc"], "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc),
                likes=as_int(row.get("likes")),
                comments=as_int(row.get("comments")),
                shares=as_int(row.get("shares")),
                raw=row,
            )
            item.process_new()
            if item.status == HarvestedPost.Status.APPROVED:
                approved += 1
            else:
                queued += 1

        self.stdout.write(self.style.SUCCESS(
            f"{approved} classified and approved, {queued} waiting for review, {existing} already harvested, {skipped} skipped"
        ))
