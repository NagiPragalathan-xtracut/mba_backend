"""Import BBA and MBA faculty profile content supplied as website forms."""

import json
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

#: Every heading this import can produce. A profile section with one of these
#: headings that the data no longer contains was left empty in the form (or
#: held only the form's blank labels) and is removed. Sections an editor added
#: under any other heading are never touched.
IMPORTED_HEADINGS = {
    "Professional Profile", "Academic Profiles", "Areas of Expertise",
    "Educational Qualifications", "Teaching Profile", "Research Profile",
    "Publications", "Research Metrics", "Funded Projects", "Patents / Copyrights",
    "Consultancy & Industry Projects", "Industry Experience",
    "Administrative Responsibilities", "Professional Memberships",
    "Awards & Recognitions", "FDPs / MDPs / Certifications", "PhD Guidance",
    "Invited Talks & Resource Person Engagements",
    "Editorial & Reviewer Responsibilities", "Professional Achievements",
    "Student Engagement", "International Exposure", "Media & Outreach",
    "Contact Information",
}

#: Profile fields filled from the form. A blank value in the form leaves
#: whatever an editor has entered in place.
PROFILE_FIELDS = {
    "email": "mail_id",
    "qualification": "qualification",
    "profile_link": "profile_link",
}


class Command(BaseCommand):
    help = "Import faculty inner profile sections from the BBA and MBA profile forms."

    @transaction.atomic
    def handle(self, *args, **options):
        with PROFILE_DATA.open(encoding="utf-8") as source:
            profiles = json.load(source)

        imported_sections = 0
        removed_sections = 0
        created_profiles = 0
        relinked_profiles = 0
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

            # The slug is the stable key: the forms spell some names differently
            # from the site ("Dr. Kavitha Ramesh" vs "Dr. Kavitha R."), so a name
            # match would create duplicates. The exact name is only a fallback for
            # a record imported before slugs were in the data; it takes the slug.
            slug = profile["slug"]
            faculty = Faculty.objects.filter(slug=slug).first()
            if faculty is None:
                faculty = Faculty.objects.filter(name=profile["name"]).first()
                if faculty is not None:
                    faculty.slug = slug
                    relinked_profiles += 1
            if faculty is None:
                faculty = Faculty(name=profile["name"], slug=slug, is_published=True)
                created_profiles += 1
            faculty.designation = designation
            for key, field in PROFILE_FIELDS.items():
                value = profile.get(key, "")
                if value:
                    setattr(faculty, field, value)
            faculty.full_clean(exclude=["slug", "image"], validate_unique=False)
            faculty.save()
            faculty.departments.add(department)

            headings = [section["heading"] for section in profile["sections"]]
            for order, section in enumerate(profile["sections"], start=1):
                FacultySection.objects.update_or_create(
                    faculty=faculty,
                    heading=section["heading"],
                    defaults={
                        "content": section["content"],
                        "display_order": order * 10,
                        "is_visible": True,
                    },
                )
                imported_sections += 1

            removed, _ = (
                faculty.sections.filter(heading__in=IMPORTED_HEADINGS)
                .exclude(heading__in=headings)
                .delete()
            )
            removed_sections += removed

            faculty.sync_related_seo()

        self.stdout.write(
            self.style.SUCCESS(
                f"Imported {imported_sections} profile sections for {len(profiles)} faculty; "
                f"created {created_profiles} faculty records; "
                f"moved {relinked_profiles} existing records to their site slug; "
                f"removed {removed_sections} sections left empty in the forms."
            )
        )
