# Generated manually on 2026-06-08

from django.db import migrations


JAVA_SUMMARY = (
    "Java is a general-purpose programming language, runtime platform, and software ecosystem built around "
    "the Java Virtual Machine. It is widely used for backend services, enterprise systems, financial "
    "software, Android-era mobile development, build tools, data infrastructure, and long-running production "
    "applications."
)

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


def update_java_page(apps, schema_editor):
    page = apps.get_model("discussions", "Page")
    page.objects.update_or_create(
        slug="java",
        defaults={
            "title": "Java",
            "topic": "Technology",
            "summary": JAVA_SUMMARY,
            "facts": JAVA_FACTS,
            "sections": JAVA_SECTIONS,
            "published": True,
            "sort_order": 1,
        },
    )


class Migration(migrations.Migration):

    dependencies = [
        ("discussions", "0009_expand_java_page"),
    ]

    operations = [
        migrations.RunPython(update_java_page, migrations.RunPython.noop),
    ]
