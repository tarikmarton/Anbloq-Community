from importlib import import_module

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError

from discussions.models import Category, Comment, Page, Post, PostSource, Tag

# The +18 forum structure is defined once, in the migration that introduced it.
ADULT_FORUM = import_module("discussions.migrations.0044_adult_forum_replaces_horror")


TOPICS = [
    (
        "Politics",
        "International politics, elections, regulation, political systems, and geopolitical analysis.",
        [
            "Global Politics",
            "Europe / EU",
            "United States",
            "Asia-Pacific",
            "Middle East & Africa",
            "Elections & Parties",
            "Law & Regulation",
            "Political Theory & Ideologies",
        ],
    ),
    (
        "Technology",
        "Software, hardware, cybersecurity, infrastructure, and digital society.",
        [
            "Software",
            "Cybersecurity",
            "Hardware",
            "Digital Society",
        ],
    ),
    (
        "Music",
        "Artists, releases, genres, scenes, live performance, production, and music history.",
        [
            "Music News",
            "Artists & Releases",
            "Genres & Scenes",
            "Live Music",
            "Production & Technology",
            "Music History & Preservation",
        ],
    ),
    (
        "Gaming",
        "Games, esports, communities, modding, exploits, industry trends, and player culture.",
        [
            ("Gaming News", "Major releases, updates, events, and platform changes."),
            ("Competitive Games", "Ranked play, balancing, metas, matchmaking, and competitive integrity."),
            ("Game Development", "Design, engines, production, publishing, and technical craft."),
            ("Mods & Modding", "Mods, mod loaders, tools, custom content, and community projects."),
            ("Servers & Communities", "Game servers, Discord communities, clans, guilds, and moderation."),
            ("Hardware & Performance", "PC builds, consoles, peripherals, settings, FPS, latency, and streaming setups."),
            ("Game Preservation", "Archiving, delisted games, servers, ROM access, and historical context."),
        ],
    ),
    (
        "Movies & TV",
        "Film, television, streaming, criticism, industry history, and screen preservation.",
        [
            "Movies",
            "Television",
            "Streaming",
            "Reviews & Criticism",
            "Film & TV Industry",
            "Screen History & Preservation",
        ],
    ),
    (
        "Internet",
        "Internet culture, online communities, creators, platforms, memes, and digital history.",
        [
            "Internet Culture",
            "Online Communities",
            "Creators & Streaming",
            "Social Platforms",
            "Digital History",
            "Memes & Viral Media",
        ],
    ),
    (
        "+18",
        ADULT_FORUM.ADULT_DESCRIPTION,
        [(name, description) for _slug, name, description in ADULT_FORUM.ADULT_SECTIONS],
    ),
]

TOPIC_SORT_ORDER = {
    "Politics": 1,
    "Gaming": 2,
    "Movies & TV": 3,
    "Internet": 4,
    "Technology": 6,
    "Music": 7,
    "+18": 8,
}


POSTS = [
    {
        "title": "Why does internet horror survive when its original platforms disappear?",
        "content": (
            "Creepypasta, analog horror, and early web series are constantly copied, re-edited, and reposted. "
            "That keeps them alive, but it also separates them from their original communities and context. "
            "Which traces matter most when internet horror moves between platforms?"
        ),
        "category": "Internet",
        "subcategory": "Digital History",
        "post_type": Post.PostType.QUESTION,
        "tags": ["Creepypasta", "Digital History"],
        "comment": "Mirrors preserve the work, while screenshots and forum archives preserve how people first understood it.",
    },
    {
        "title": "Global elections are becoming a platform governance issue",
        "content": (
            "Search engines, social platforms, and messaging apps now shape how voters encounter political "
            "claims during election cycles. The hard question is whether platform rules can reduce manipulation "
            "without becoming opaque political gatekeeping."
        ),
        "category": "Politics",
        "subcategory": "Elections & Parties",
        "post_type": Post.PostType.ANALYSIS,
        "tags": ["Election", "Platforms", "Democracy"],
        "comment": "Transparency reports should explain enforcement patterns, not only raw takedown totals.",
    },
    {
        "title": "Do streaming catalogs erase more film history than they preserve?",
        "content": (
            "Streaming made many films easier to reach, but licensing cycles also make entire catalogs disappear "
            "without warning. Physical releases, local archives, and restoration projects may now carry more of "
            "screen history than the services that dominate everyday viewing."
        ),
        "category": "Movies & TV",
        "subcategory": "Screen History & Preservation",
        "post_type": Post.PostType.OPINION,
        "tags": ["Streaming", "Film Preservation", "Lost Media"],
        "comment": "A title being available today is not the same as a durable public archive.",
    },
    {
        "title": "Cybersecurity policy needs more useful disclosure incentives",
        "content": (
            "Security researchers, software vendors, and governments often agree that responsible disclosure matters, "
            "but the incentives still push many findings into silence or private markets. Better policy should protect "
            "good-faith reporting without giving vendors indefinite control over public knowledge."
        ),
        "category": "Technology",
        "subcategory": "Cybersecurity",
        "post_type": Post.PostType.ANALYSIS,
        "tags": ["Cybersecurity", "Regulation", "Software"],
        "comment": "Disclosure windows should account for exploit containment, but the timeline cannot be indefinite.",
    },
    {
        "title": "Minecraft servers need clearer rules for exploit disclosure",
        "content": (
            "Large Minecraft communities sit between hobby projects and real platforms. When dupes, plugin flaws, "
            "or client-side exploits appear, server owners need ways to handle disclosure without rewarding abuse "
            "or hiding issues from players who are affected."
        ),
        "category": "Gaming",
        "subcategory": "Servers & Communities",
        "post_type": Post.PostType.DISCUSSION,
        "tags": ["Gaming", "Minecraft", "Exploits", "Anti-Cheat"],
        "comment": "Clear reporting paths help separate good-faith disclosure from griefing or blackmail.",
    },
]

JAVA_FACTS = [
    {"label": "Type", "value": "Programming language and runtime platform"},
    {"label": "First released", "value": "1995"},
    {"label": "Created by", "value": "Sun Microsystems"},
    {"label": "Major steward", "value": "OpenJDK ecosystem and Oracle-led Java governance"},
    {"label": "Runtime", "value": "Java Virtual Machine"},
    {"label": "Code format", "value": "Source code compiled to JVM bytecode"},
    {"label": "Paradigm", "value": "Class-based, object-oriented, strongly typed"},
    {"label": "Package format", "value": "JAR files and modular runtime images"},
    {"label": "Common tools", "value": "javac, jshell, Maven, Gradle, JUnit"},
    {"label": "Common frameworks", "value": "Spring, Jakarta EE, Quarkus, Micronaut"},
    {"label": "Not the same as", "value": "JavaScript"},
]


JAVA_SECTIONS = [
    {
        "heading": "What Java is",
        "body": (
            "Java is a programming language, but it is also a runtime platform and an ecosystem. A typical Java "
            "program is written as source code, compiled into bytecode, and executed by the Java Virtual Machine. "
            "That separation between source code and runtime is central to Java's identity: the same application can "
            "often move between operating systems without being rewritten for each machine.\n\n"
            "This portability was never the whole story. Java became durable because it gave large teams a stable "
            "language, predictable tooling, strong library support, and a runtime that could be tuned for serious "
            "production workloads. Many Java systems are not visible to ordinary users, but they sit behind payment "
            "systems, government portals, internal business tools, search infrastructure, logistics software, and "
            "long-running backend services.\n\n"
            "Java should not be confused with JavaScript. The names are similar, but the languages have different "
            "histories, runtimes, syntax traditions, and dominant use cases. Java is usually associated with JVM "
            "bytecode and backend systems; JavaScript is associated with browsers, Node.js, and the web application "
            "ecosystem."
        ),
    },
    {
        "heading": "History and survival",
        "body": (
            "Java became public in 1995 after development at Sun Microsystems. Its early identity was tied to "
            "portable networked applications, browser applets, and the promise that software could run wherever a "
            "compatible runtime existed. The applet era eventually collapsed, but Java did not disappear with it.\n\n"
            "The language survived because it moved into places where stability mattered more than novelty. Banks, "
            "large companies, universities, telecom providers, public agencies, and enterprise vendors adopted Java "
            "for systems that needed to be maintained over many years. That gave Java a different cultural position "
            "from languages that rise mainly through startup fashion or short-lived developer hype.\n\n"
            "Java's history is also a history of governance and ecosystem conflict. Sun created it, Oracle later "
            "became the major corporate steward, and OpenJDK became the central open implementation. This mix of open "
            "source infrastructure, corporate control, standards processes, and long-term compatibility is one reason "
            "Java debates often become debates about platform power, not only syntax."
        ),
    },
    {
        "heading": "The JVM and runtime model",
        "body": (
            "The Java Virtual Machine is the runtime that executes Java bytecode. It loads classes, manages memory, "
            "runs garbage collection, applies security boundaries, and can optimize hot code through just-in-time "
            "compilation. For many production systems, the JVM is more important than the Java language alone.\n\n"
            "A JVM application can become faster after it has been running for a while because the runtime observes "
            "which code paths matter and optimizes them. That model differs from native compilation, where more of "
            "the optimization happens before the program starts. It also creates tradeoffs: Java can perform very "
            "well in long-running services, but startup time and memory use can matter in small tools, serverless "
            "functions, and constrained containers.\n\n"
            "The JVM is also a platform for other languages. Kotlin, Scala, Groovy, and Clojure all use the JVM in "
            "different ways. This means a system can belong to the Java ecosystem even when parts of the codebase are "
            "not written in Java syntax."
        ),
    },
    {
        "heading": "Language design and type system",
        "body": (
            "Java is class-based, object-oriented, strongly typed, and organized around packages, classes, "
            "interfaces, methods, and fields. The language makes many relationships explicit at compile time. That "
            "can help large teams understand old code, catch some mistakes early, and refactor systems with more "
            "confidence than they might have in a loosely typed codebase.\n\n"
            "The cost is ceremony. Java code can feel repetitive because it often names types, structures, and "
            "relationships directly. In small programs this can feel heavy. In large codebases, the same explicitness "
            "can become useful documentation. Whether Java feels clean or bloated often depends on the size of the "
            "system, the framework choices, and the discipline of the team maintaining it.\n\n"
            "Modern Java has added features that reduce some older friction, including records, pattern matching, "
            "better switch expressions, local variable inference, and other language improvements. These additions do "
            "not turn Java into Kotlin, Python, or Go, but they show that Java is still evolving instead of only "
            "preserving a 1990s programming style."
        ),
    },
    {
        "heading": "Libraries, packages, and build tools",
        "body": (
            "Java has a large standard library for collections, files, networking, dates, concurrency, text handling, "
            "reflection, security, and many other common tasks. This matters because long-lived systems need more than "
            "a language grammar. They need dependable building blocks that will still exist after individual packages "
            "or trends disappear.\n\n"
            "Most Java projects also depend on third-party libraries. JAR files, Maven repositories, Gradle builds, "
            "dependency scopes, version conflicts, and transitive dependencies are part of ordinary Java work. Maven "
            "and Gradle can feel complex, but they make builds repeatable and visible in environments where one broken "
            "dependency can affect a large production system.\n\n"
            "This dependency culture is both a strength and a risk. Java teams can draw on decades of libraries, "
            "frameworks, testing tools, and monitoring integrations. They also have to manage old dependencies, "
            "security advisories, incompatible upgrades, abandoned packages, and build files that become difficult to "
            "read after years of incremental changes."
        ),
    },
    {
        "heading": "Framework ecosystem",
        "body": (
            "Java's framework ecosystem is one of the main reasons the language remains relevant. Spring is the "
            "dominant modern framework family for web services, dependency injection, persistence, configuration, "
            "security, and cloud deployment. Jakarta EE continues the older enterprise Java lineage, while Quarkus and "
            "Micronaut respond to newer pressure from containers, faster startup times, and lower memory budgets.\n\n"
            "Frameworks can make Java productive because they provide common patterns for routing, validation, "
            "database access, authentication, background jobs, messaging, and configuration. They also create a shared "
            "language between teams. A developer who understands one large Spring service can often understand another "
            "Spring service faster than a completely custom backend.\n\n"
            "The weakness is that the framework can become the real system. A Java project may be less about the Java "
            "language and more about annotations, dependency injection, generated proxies, configuration files, and "
            "framework lifecycle rules. This is why arguments about Java often become arguments about Spring, Jakarta "
            "EE, or enterprise architecture."
        ),
    },
    {
        "heading": "Backend, enterprise, and institutional software",
        "body": (
            "Java is common in backend services, internal business platforms, financial systems, public-sector "
            "software, payment infrastructure, logistics tools, insurance systems, and large administrative systems. "
            "These projects often value hiring depth, long-term support, predictable deployment, and compatibility "
            "more than small syntax improvements.\n\n"
            "This is why Java has a reputation for enterprise software. Supporters see a stable platform that can "
            "carry important systems for decades. Critics see bureaucratic architecture, old dependencies, slow "
            "release cycles, and frameworks that make simple tasks feel oversized. Both views can be true in different "
            "organizations.\n\n"
            "A useful way to understand Java is to look at where failure is expensive. If a payment system, tax portal, "
            "or internal logistics platform breaks, the problem is not only technical. It becomes operational, legal, "
            "financial, and reputational. Java's culture developed around that kind of environment."
        ),
    },
    {
        "heading": "Android and mobile legacy",
        "body": (
            "Java was central to Android development for many years. Android does not run ordinary server-side Java in "
            "a simple way; it uses its own runtime, libraries, packaging model, and build tooling. Still, Java syntax "
            "and Java-like APIs shaped a large part of early Android application development.\n\n"
            "Kotlin later became a preferred Android language for many teams, but Java did not vanish from mobile "
            "software. Old applications, libraries, tutorials, build scripts, enterprise Android apps, and legacy code "
            "still preserve Java's role in the platform. This is another example of Java's persistence: even when a "
            "newer language becomes more fashionable for new work, older Java code remains part of the maintenance "
            "landscape.\n\n"
            "The Android case also shows why language history matters. A technical choice made for one generation of "
            "apps can shape hiring, education, tooling, library design, and migration costs for many years afterward."
        ),
    },
    {
        "heading": "Concurrency, performance, and runtime tradeoffs",
        "body": (
            "Java has long supported multithreaded programming, executors, concurrent collections, synchronization, "
            "and runtime tuning. The JVM can optimize heavily used code paths, and modern garbage collectors can "
            "support serious server workloads when configured well. This is one reason Java remains common in "
            "high-throughput backend systems.\n\n"
            "Performance is not a single question. Java may perform well in a long-running service, but feel less "
            "appropriate for a command-line tool that should start instantly. It may be efficient enough for a large "
            "API system, but too memory-heavy for a small container. It may reduce manual memory errors through "
            "garbage collection, while introducing different concerns around pauses, allocation patterns, and runtime "
            "configuration.\n\n"
            "Good Java performance depends on knowing the workload. The important questions are not only whether Java "
            "is fast, but what kind of latency is acceptable, how much memory is available, how long the process runs, "
            "how predictable the load is, and how much operational tuning the team can handle."
        ),
    },
    {
        "heading": "Strengths, criticism, and tradeoffs",
        "body": (
            "Java's strengths are durability, ecosystem size, tooling, documentation, hiring availability, static "
            "types, runtime maturity, and compatibility with old systems. These strengths are most visible in projects "
            "that are expected to survive leadership changes, team turnover, audits, migrations, and years of gradual "
            "maintenance.\n\n"
            "The criticism is also real. Java can be verbose. Frameworks can become heavy. Enterprise codebases can "
            "grow layers of abstractions that nobody wants to touch. XML-era configuration, annotation-heavy designs, "
            "outdated dependencies, and rigid architecture can make some Java systems feel older than they need to be.\n\n"
            "The real debate is not whether Java is good or bad in the abstract. It is whether Java's stability, "
            "tooling, and institutional depth are worth the ceremony and complexity in a specific project. For some "
            "systems the answer is yes. For others, a smaller language or lighter framework may be the better choice."
        ),
    },
    {
        "heading": "Security and long-term maintenance",
        "body": (
            "Java systems can be secure or insecure depending on dependency hygiene, runtime updates, framework "
            "configuration, authentication design, input validation, logging practices, and operational discipline. "
            "The scale of the ecosystem means that vulnerability response is not optional. Teams have to know what "
            "they depend on and how quickly they can patch it.\n\n"
            "Long-term maintenance is often the hardest Java problem. Many old systems still run important processes, "
            "but the people who wrote them may be gone, the build pipeline may be outdated, and the dependencies may "
            "be several major versions behind. Rewriting everything can be risky, but preserving everything without "
            "modernization creates its own risk.\n\n"
            "This makes Java maintenance a political and organizational topic as much as a technical one. Teams have "
            "to decide what to preserve, what to replace, what to document, and how much risk the organization can "
            "accept while changing software that already works."
        ),
    },
    {
        "heading": "Anbloq discussion context",
        "body": (
            "Java is a useful Anbloq page because it is not a short-lived trend. It has old arguments, old codebases, "
            "old institutions, repeated criticism, repeated defenses, and decades of visible software history. A Java "
            "thread can be about language design, but it can also be about corporate control, enterprise culture, "
            "technical debt, migration economics, Android history, backend defaults, or the politics of software "
            "maintenance.\n\n"
            "Good Java discussions should separate claims. One argument may be about syntax. Another may be about JVM "
            "performance. Another may be about Spring. Another may be about hiring. Another may be about whether old "
            "systems should be rewritten at all. Keeping those arguments separate makes the debate more readable and "
            "more useful over time.\n\n"
            "This page should act as durable context for those debates. Threads can argue about Java's future, but the "
            "page should preserve the baseline: what Java is, why it lasted, why organizations keep using it, where "
            "it creates friction, and why its history still matters."
        ),
    },
]


PAGES = [
    {
        "title": "Java",
        "slug": "java",
        "topic": "Technology",
        "sort_order": 1,
        "summary": (
            "Java is a general-purpose programming language, runtime platform, and software ecosystem built around "
            "the Java Virtual Machine. It is widely used for backend services, enterprise systems, financial "
            "software, Android-era mobile development, build tools, data infrastructure, and long-running production "
            "applications."
        ),
        "facts": JAVA_FACTS,
        "sections": JAVA_SECTIONS,
    },
]


class Command(BaseCommand):
    help = "Seed the Anbloq MVP with categories, a demo user, posts, tags, and comments."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Demo data is available only in local development.")
        categories = {}

        for legacy_slug in ("anime", "business", "artificial-intelligence", "horror"):
            legacy = Category.objects.filter(
                slug=legacy_slug,
                parent__isnull=True,
            ).first()
            if legacy:
                legacy.children.update(is_active=False)
                legacy.is_active = False
                legacy.save(update_fields=["is_active"])

        Category.objects.filter(slug="internet-and-platforms").update(
            is_active=False
        )

        for name, description, children in TOPICS:
            sort_order = TOPIC_SORT_ORDER[name]
            parent, _ = Category.objects.get_or_create(
                name=name,
                defaults={"description": description, "sort_order": sort_order},
            )
            parent.description = description
            parent.sort_order = sort_order
            parent.is_active = True
            parent.save()
            categories[name] = parent
            active_child_names = []

            for child_index, child_data in enumerate(children, start=1):
                if isinstance(child_data, tuple):
                    child_name, child_description = child_data
                else:
                    child_name = child_data
                    child_description = f"{child_name} discussions and analysis."

                child, _ = Category.objects.get_or_create(
                    name=child_name,
                    parent=parent,
                    defaults={
                        "description": child_description,
                        "sort_order": child_index,
                    },
                )
                child.description = child_description
                child.sort_order = child_index
                child.is_active = True
                child.save()
                categories[child_name] = child
                active_child_names.append(child_name)

            if parent.slug == "gaming":
                parent.children.exclude(name__in=active_child_names).update(
                    is_active=False
                )

        user, created = User.objects.get_or_create(
            username="anbloq_editor",
            defaults={"email": "editor@anbloq.local"},
        )
        if created:
            user.set_unusable_password()
            user.save()
            user.profile.display_name = "Anbloq Editor"
            user.profile.bio = "Curates lasting discussions across politics, music, gaming, film, and internet culture."
            user.profile.location = "Global"
            user.profile.save()
        elif user.profile.bio.startswith("Curates early discussions across"):
            user.profile.bio = "Curates lasting discussions across politics, music, gaming, film, and internet culture."
            user.profile.save(update_fields=["bio", "updated_at"])

        for post_data in POSTS:
            subcategory = categories[post_data["subcategory"]]
            post, _ = Post.objects.get_or_create(
                title=post_data["title"],
                defaults={
                    "content": post_data["content"],
                    "author": user,
                    "category": categories[post_data["category"]],
                    "subcategory": subcategory,
                    "post_type": post_data["post_type"],
                },
            )

            tags = []
            for tag_name in post_data["tags"]:
                tag, _ = Tag.objects.get_or_create(name=tag_name)
                tags.append(tag)
            post.tags.set(tags)

            Comment.objects.get_or_create(
                post=post,
                author=user,
                content=post_data["comment"],
                defaults={"debate_label": Comment.DebateLabel.ADDITION},
            )

            PostSource.objects.get_or_create(
                post=post,
                source_url=f"https://example.org/anbloq-demo/{post.slug}",
                defaults={
                    "title": f"Background source for {post.title}",
                    "source_platform": "Example",
                },
            )

        for page_data in PAGES:
            page, _ = Page.objects.get_or_create(
                slug=page_data["slug"],
                defaults={
                    "title": page_data["title"],
                    "topic": page_data["topic"],
                    "summary": page_data["summary"],
                    "facts": page_data["facts"],
                    "sections": page_data["sections"],
                    "published": True,
                    "sort_order": page_data["sort_order"],
                },
            )
            page.title = page_data["title"]
            page.topic = page_data["topic"]
            page.summary = page_data["summary"]
            page.facts = page_data["facts"]
            page.sections = page_data["sections"]
            page.published = True
            page.sort_order = page_data["sort_order"]
            page.save()

        self.stdout.write(self.style.SUCCESS("Seeded Anbloq MVP data."))
