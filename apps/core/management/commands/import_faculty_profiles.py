"""Import BBA and MBA faculty profile content supplied as website forms."""

import html
import json
import re
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.core.models import Department
from apps.faculty.models import Designation, Faculty, FacultySection


PROFILE_DATA = Path(__file__).resolve().parents[1] / "data" / "faculty_profiles.json"
COURSE_DEPARTMENTS = {
    "BBA": ("Business Administration", "business-administration"),
    "MBA": ("Master of Business Administration", "master-of-business-administration"),
}


def as_html(text):
    """Render source paragraphs as safe, readable rich-text HTML."""
    paragraphs = [line.strip() for line in text.splitlines() if line.strip()]
    return "".join(f"<p>{html.escape(line)}</p>" for line in paragraphs)


class Command(BaseCommand):
    help = "Import faculty inner profile sections from the BBA and MBA profile forms."

    @transaction.atomic
    def handle(self, *args, **options):
        with PROFILE_DATA.open(encoding="utf-8") as source:
            profiles = json.load(source)

        imported_sections = 0
        created_profiles = 0
        for profile in profiles:
            course = profile["course"]
            try:
                department_name, department_slug = COURSE_DEPARTMENTS[course]
            except KeyError as exc:
                raise ValueError(f"Unknown faculty course: {course}") from exc

            department, _ = Department.objects.get_or_create(
                slug=department_slug,
                defaults={"name": department_name, "is_active": True},
            )
            designation, _ = Designation.objects.get_or_create(
                name=profile["designation"],
                defaults={"is_active": True},
            )

            faculty = Faculty.objects.filter(name=profile["name"]).first()
            if faculty is None:
                faculty = Faculty.objects.create(
                    name=profile["name"],
                    designation=designation,
                    is_published=True,
                )
                created_profiles += 1
            else:
                faculty.designation = designation
                faculty.save()
            faculty.departments.add(department)

            for order, section in enumerate(profile["sections"], start=1):
                FacultySection.objects.update_or_create(
                    faculty=faculty,
                    heading=section["heading"],
                    defaults={
                        "content": as_html(section["content"]),
                        "display_order": order * 10,
                        "is_visible": True,
                    },
                )
                imported_sections += 1

            faculty.sync_related_seo()

        self.stdout.write(
            self.style.SUCCESS(
                f"Imported {imported_sections} profile sections for {len(profiles)} faculty; "
                f"created {created_profiles} faculty records."
            )
        )
