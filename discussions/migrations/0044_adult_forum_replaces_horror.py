from django.db import migrations


ADULT_SLUG = "18-plus"
ADULT_DESCRIPTION = (
    "Adult topics for members who confirmed they are 18 or older. "
    "Every blog here is marked NSFW and hidden unless NSFW posts are enabled."
)

ADULT_SECTIONS = [
    (
        "sexuality-and-identity",
        "Sexuality & Identity",
        "Orientation, gender, desire, and personal identity in adult conversation.",
    ),
    (
        "relationships-and-dating",
        "Relationships & Dating",
        "Dating, relationships, open relationships, breakups, and intimacy.",
    ),
    (
        "sexual-health-and-education",
        "Sexual Health & Education",
        "Sex education, contraception, sexual health, and medical questions.",
    ),
    (
        "kink-and-fetish",
        "Kink & Fetish",
        "Consensual kink, fetishes, BDSM, safety, and community norms.",
    ),
    (
        "erotic-writing-and-art",
        "Erotic Writing & Art",
        "Erotic literature, nude art, photography, and their history.",
    ),
    (
        "adult-industry",
        "Adult Industry",
        "The adult entertainment business, creators, platforms, and regulation.",
    ),
    (
        "sex-work-and-rights",
        "Sex Work & Rights",
        "Sex work, labor rights, safety, and the law around it.",
    ),
    (
        "nudism-and-body",
        "Nudism & Body",
        "Naturism, body image, body positivity, and nudity in public life.",
    ),
    (
        "mature-games",
        "Mature Games",
        "Games rated for adults, adult mods, and age ratings.",
    ),
    (
        "mature-film-and-series",
        "Mature Film & Series",
        "Films and series for adult audiences, censorship, and age ratings.",
    ),
    (
        "drugs-and-harm-reduction",
        "Drugs & Harm Reduction",
        "Substances, drug policy, safer use, and harm reduction.",
    ),
    (
        "alcohol-and-nightlife",
        "Alcohol & Nightlife",
        "Drinks, bars, clubs, festivals, and nightlife culture.",
    ),
    (
        "gambling-and-betting",
        "Gambling & Betting",
        "Casinos, sports betting, poker, odds, and gambling regulation.",
    ),
    (
        "true-crime",
        "True Crime",
        "Real criminal cases, investigations, trials, and their coverage.",
    ),
    (
        "dark-humor",
        "Dark Humor",
        "Black humor, offensive jokes, and comedy without a safety net.",
    ),
    (
        "taboo-topics",
        "Taboo Topics",
        "Subjects that are usually avoided, discussed openly between adults.",
    ),
    (
        "confessions",
        "Confessions",
        "Personal confessions, secrets, and stories told without a filter.",
    ),
    (
        "controversial-debates",
        "Controversial Debates",
        "Provocative questions and debates that need an adult audience.",
    ),
]


def add_adult_forum(apps, schema_editor):
    Category = apps.get_model("discussions", "Category")

    horror = Category.objects.filter(slug="horror", parent__isnull=True).first()
    if horror:
        horror.children.update(is_active=False)
        horror.is_active = False
        horror.save(update_fields=["is_active"])

    adult, _ = Category.objects.update_or_create(
        slug=ADULT_SLUG,
        defaults={
            "name": "+18",
            "description": ADULT_DESCRIPTION,
            "parent": None,
            "sort_order": 8,
            "is_active": True,
        },
    )

    for sort_order, (slug, name, description) in enumerate(ADULT_SECTIONS, 1):
        Category.objects.update_or_create(
            slug=slug,
            defaults={
                "name": name,
                "description": description,
                "parent": adult,
                "sort_order": sort_order,
                "is_active": True,
            },
        )


def restore_horror_forum(apps, schema_editor):
    Category = apps.get_model("discussions", "Category")

    adult = Category.objects.filter(slug=ADULT_SLUG, parent__isnull=True).first()
    if adult:
        adult.children.update(is_active=False)
        adult.is_active = False
        adult.save(update_fields=["is_active"])

    horror = Category.objects.filter(slug="horror", parent__isnull=True).first()
    if horror:
        horror.children.update(is_active=True)
        horror.is_active = True
        horror.save(update_fields=["is_active"])


class Migration(migrations.Migration):
    dependencies = [("discussions", "0043_comment_comment_post_visible_idx_and_more")]

    operations = [
        migrations.RunPython(add_adult_forum, restore_horror_forum),
    ]
