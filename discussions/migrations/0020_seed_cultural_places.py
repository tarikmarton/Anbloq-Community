from decimal import Decimal

from django.db import migrations
from django.utils.text import slugify


PLACES = [
    {
        "title": "Anbloq Historical Sight",
        "summary": "A founder-era historical point for preserved events, old buildings, and public memory.",
        "description": "This place anchors the cultural map as a durable historical sight. It can hold reconstructed buildings, timelines, old civic records, and debates about how public memory should be preserved without turning history into a disposable feed.",
        "place_type": "historical_sight",
        "region": "Anbloq",
        "era": "Founder era",
        "design_notes": "Stone archive walls, visible dates, locked rooms for preserved events, and quiet source panels.",
        "map_x": Decimal("24.00"),
        "map_y": Decimal("30.00"),
        "tags": ["History", "Archive", "Founder Era"],
    },
    {
        "title": "Civic Market Reconstruction",
        "summary": "A digital reconstruction of an old public market and its political meeting culture.",
        "description": "The market reconstruction preserves trade routes, local arguments, informal political gathering points, and the layered culture of public squares. Visitors should be able to read records, inspect stalls, and follow how civic disputes changed over time.",
        "place_type": "real_reconstruction",
        "region": "Europe",
        "era": "19th century",
        "design_notes": "Dense walking paths, notice boards, merchant records, and source markers for disputed details.",
        "map_x": Decimal("45.00"),
        "map_y": Decimal("42.00"),
        "tags": ["Europe", "Architecture", "Civic Culture"],
    },
    {
        "title": "Textile Memory Stay",
        "summary": "A cultural stay built around regional craft, domestic rooms, fabric patterns, and oral history.",
        "description": "This cultural stay gives visitors a quiet interior space for regional textile history. It preserves patterns, tools, craft stories, room layouts, and domestic memory as a cultural record rather than a short-lived image gallery.",
        "place_type": "cultural_stay",
        "region": "Anatolia",
        "era": "20th century",
        "design_notes": "Low light, woven surfaces, room-by-room audio traces, and annotated object shelves.",
        "map_x": Decimal("64.00"),
        "map_y": Decimal("28.00"),
        "tags": ["Craft", "Oral History", "Architecture"],
    },
    {
        "title": "Virtual Museum of Digital Communities",
        "summary": "A museum for long-running servers, game communities, forums, and platform memory.",
        "description": "This virtual museum treats digital communities as serious culture. It can preserve server histories, modding scenes, platform conflicts, old screenshots, creator notes, and traces of communities that shaped how people gathered online.",
        "place_type": "virtual_museum",
        "region": "Internet",
        "era": "2000s to present",
        "design_notes": "Archive terminals, server rooms, timeline corridors, and preserved community artifacts.",
        "map_x": Decimal("72.00"),
        "map_y": Decimal("58.00"),
        "tags": ["Gaming", "Internet", "Digital Preservation"],
    },
    {
        "title": "Unbuilt City Room",
        "summary": "A fantasy place for imagined architecture, unreal cities, and community-made cultural myths.",
        "description": "The Unbuilt City Room is a space for speculative and community-made culture. It gives creators a place to document fictional districts, rituals, buildings, and myths while keeping their authorship and creation dates visible.",
        "place_type": "fantasy_place",
        "region": "Imagined",
        "era": "Open timeline",
        "design_notes": "Hard-edged map fragments, unfinished rooms, named districts, and visible creator records.",
        "map_x": Decimal("36.00"),
        "map_y": Decimal("70.00"),
        "tags": ["Fiction", "Worldbuilding", "Community"],
    },
    {
        "title": "Debate Square",
        "summary": "A community spot for cultural events, public feedback, and visible long-running arguments.",
        "description": "Debate Square is the map point for community exchange. It should host event notes, public feedback, recurring arguments, and archived decisions so that culture on the map remains a visible civic process rather than a hidden moderation queue.",
        "place_type": "community_spot",
        "region": "Anbloq",
        "era": "Current",
        "design_notes": "Notice wall, event ledger, visible moderation-risk rules, and paths to related old discussions.",
        "map_x": Decimal("54.00"),
        "map_y": Decimal("78.00"),
        "tags": ["Community", "Events", "Debate"],
    },
]


def seed_cultural_places(apps, schema_editor):
    CulturalPlace = apps.get_model("discussions", "CulturalPlace")
    Tag = apps.get_model("discussions", "Tag")

    for place_data in PLACES:
        defaults = place_data.copy()
        tag_names = defaults.pop("tags")
        defaults["slug"] = slugify(place_data["title"])
        place, _ = CulturalPlace.objects.get_or_create(
            slug=defaults["slug"],
            defaults=defaults,
        )
        tags = []
        for tag_name in tag_names:
            tag = Tag.objects.filter(name=tag_name).first()
            if tag is None:
                tag, _ = Tag.objects.get_or_create(
                    slug=slugify(tag_name),
                    defaults={"name": tag_name},
                )
            tags.append(tag)
        place.tags.set(tags)


def remove_seed_cultural_places(apps, schema_editor):
    CulturalPlace = apps.get_model("discussions", "CulturalPlace")
    CulturalPlace.objects.filter(title__in=[place["title"] for place in PLACES]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("discussions", "0019_cultural_places"),
    ]

    operations = [
        migrations.RunPython(seed_cultural_places, remove_seed_cultural_places),
    ]
