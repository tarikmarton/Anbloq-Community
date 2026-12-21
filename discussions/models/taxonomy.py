from datetime import timedelta

from django.db import models
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

REVIVAL_GAP = timedelta(days=30)

# Every blog in this forum (or its subforums) is marked NSFW automatically.
ADULT_FORUM_SLUG = "18-plus"
from .common import unique_slug


CATEGORY_NAME_TRANSLATIONS = {
    "politics": _("Politics"),
    "business": _("Business"),
    "gaming": _("Gaming"),
    "anime": _("Anime"),
    "movies-and-tv": _("Movies & TV"),
    "artificial-intelligence": _("Artificial Intelligence"),
    "internet": _("Internet"),
    "horror": _("Horror"),
    "technology": _("Technology"),
    "music": _("Music"),
    "global-politics": _("Global Politics"),
    "europe--eu": _("Europe / EU"),
    "united-states": _("United States"),
    "asia-pacific": _("Asia-Pacific"),
    "middle-east-and-africa": _("Middle East & Africa"),
    "elections-and-parties": _("Elections & Parties"),
    "law-and-regulation": _("Law & Regulation"),
    "political-theory-and-ideologies": _("Political Theory & Ideologies"),
    "startups": _("Startups"),
    "finance": _("Finance"),
    "companies-and-markets": _("Companies & Markets"),
    "economy": _("Economy"),
    "work-and-careers": _("Work & Careers"),
    "software": _("Software"),
    "cybersecurity": _("Cybersecurity"),
    "hardware": _("Hardware"),
    "internet-and-platforms": _("Internet & Platforms"),
    "digital-society": _("Digital Society"),
    "music-news": _("Music News"),
    "artists-and-releases": _("Artists & Releases"),
    "genres-and-scenes": _("Genres & Scenes"),
    "live-music": _("Live Music"),
    "production-and-technology": _("Production & Technology"),
    "music-history-and-preservation": _("Music History & Preservation"),
    "ai-news": _("AI News"),
    "ai-tools": _("AI Tools"),
    "ai-and-work": _("AI & Work"),
    "ai-ethics": _("AI Ethics"),
    "ai-regulation": _("AI Regulation"),
    "gaming-news": _("Gaming News"),
    "minecraft": _("Minecraft"),
    "roblox": _("Roblox"),
    "esports": _("Esports"),
    "competitive-games": _("Competitive Games"),
    "game-development": _("Game Development"),
    "mods-and-modding": _("Mods & Modding"),
    "servers-and-communities": _("Servers & Communities"),
    "exploits-and-anti-cheat": _("Exploits & Anti-Cheat"),
    "speedrunning": _("Speedrunning"),
    "strategy-and-guides": _("Strategy & Guides"),
    "hardware-and-performance": _("Hardware & Performance"),
    "pc-gaming": _("PC Gaming"),
    "console-gaming": _("Console Gaming"),
    "mobile-gaming": _("Mobile Gaming"),
    "indie-games": _("Indie Games"),
    "streaming-and-creators": _("Streaming & Creators"),
    "retro-gaming": _("Retro Gaming"),
    "vr-and-ar-gaming": _("VR & AR Gaming"),
    "game-preservation": _("Game Preservation"),
    "anime-news": _("Anime News"),
    "anime-series": _("Anime Series"),
    "manga": _("Manga"),
    "studios-and-industry": _("Studios & Industry"),
    "fandom-and-culture": _("Fandom & Culture"),
    "anime-history-and-preservation": _("Anime History & Preservation"),
    "movies": _("Movies"),
    "television": _("Television"),
    "streaming": _("Streaming"),
    "reviews-and-criticism": _("Reviews & Criticism"),
    "film-and-tv-industry": _("Film & TV Industry"),
    "screen-history-and-preservation": _("Screen History & Preservation"),
    "internet-culture": _("Internet Culture"),
    "online-communities": _("Online Communities"),
    "creators-and-streaming": _("Creators & Streaming"),
    "social-platforms": _("Social Platforms"),
    "digital-history": _("Digital History"),
    "memes-and-viral-media": _("Memes & Viral Media"),
    "horror-film-and-tv": _("Horror Film & TV"),
    "horror-games": _("Horror Games"),
    "horror-literature-and-comics": _("Horror Literature & Comics"),
    "internet-horror": _("Internet Horror"),
    "paranormal-and-folklore": _("Paranormal & Folklore"),
    "lost-media": _("Lost Media"),
    "sexuality-and-identity": _("Sexuality & Identity"),
    "relationships-and-dating": _("Relationships & Dating"),
    "sexual-health-and-education": _("Sexual Health & Education"),
    "kink-and-fetish": _("Kink & Fetish"),
    "erotic-writing-and-art": _("Erotic Writing & Art"),
    "adult-industry": _("Adult Industry"),
    "sex-work-and-rights": _("Sex Work & Rights"),
    "nudism-and-body": _("Nudism & Body"),
    "mature-games": _("Mature Games"),
    "mature-film-and-series": _("Mature Film & Series"),
    "drugs-and-harm-reduction": _("Drugs & Harm Reduction"),
    "alcohol-and-nightlife": _("Alcohol & Nightlife"),
    "gambling-and-betting": _("Gambling & Betting"),
    "true-crime": _("True Crime"),
    "dark-humor": _("Dark Humor"),
    "taboo-topics": _("Taboo Topics"),
    "confessions": _("Confessions"),
    "controversial-debates": _("Controversial Debates"),
}


class CategoryQuerySet(models.QuerySet):
    def general_forums(self):
        """Exclude knowledge discussions and their subforums from general choices."""
        return self.filter(knowledge_forum__isnull=True, parent__knowledge_forum__isnull=True)


class Category(models.Model):
    objects = CategoryQuerySet.as_manager()

    name = models.CharField(_("name"), max_length=80)
    slug = models.SlugField(_("slug"), max_length=100, unique=True, blank=True)
    description = models.TextField(_("description"), blank=True)
    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        related_name="children",
        verbose_name=_("parent category"),
        blank=True,
        null=True,
    )
    sort_order = models.PositiveIntegerField(_("sort order"), default=0)
    is_active = models.BooleanField(_("active"), default=True)

    class Meta:
        verbose_name = _("category")
        verbose_name_plural = _("categories")
        ordering = ["sort_order", "name"]

    def __str__(self):
        if self.parent:
            return f"{self.parent.localized_name} / {self.localized_name}"
        return str(self.localized_name)

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self, self.name)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("category", kwargs={"slug": self.slug})

    @property
    def is_parent(self):
        return self.parent_id is None

    @property
    def is_adult(self):
        if self.slug == ADULT_FORUM_SLUG:
            return True
        return bool(self.parent_id and self.parent.slug == ADULT_FORUM_SLUG)

    @property
    def localized_name(self):
        return CATEGORY_NAME_TRANSLATIONS.get(self.slug, self.name)


class Tag(models.Model):
    name = models.CharField(_("name"), max_length=60, unique=True)
    slug = models.SlugField(_("slug"), max_length=80, unique=True, blank=True)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta:
        verbose_name = _("tag")
        verbose_name_plural = _("tags")
        ordering = ["name"]

    def __str__(self):
        return f"#{self.name}"

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self, self.name)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("tag_detail", kwargs={"slug": self.slug})
