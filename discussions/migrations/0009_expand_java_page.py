# Generated manually on 2026-06-07

from django.db import migrations


JAVA_PAGE = {
    "title": "Java",
    "slug": "java",
    "topic": "Technology",
    "summary": (
        "Java is a general-purpose programming language, runtime platform, and software ecosystem built around "
        "the Java Virtual Machine. It is widely used for backend services, enterprise systems, financial "
        "software, Android-era mobile development, build tools, data infrastructure, and long-running production "
        "applications."
    ),
    "facts": [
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
    ],
    "sections": [
        {
            "heading": "Overview",
            "body": (
                "Java is both a language and a platform. A Java program is usually written in .java source files, "
                "compiled into bytecode, and executed by the Java Virtual Machine. That architecture made Java "
                "important for software that needed to run across operating systems while keeping one main codebase.\n\n"
                "The language is known for explicit structure, long-lived libraries, large tooling ecosystems, and "
                "production stability. It is less defined by novelty than by the amount of software, institutional "
                "knowledge, and operational practice built around it."
            ),
        },
        {
            "heading": "History",
            "body": (
                "Java emerged at Sun Microsystems in the 1990s and became public in 1995. Its early pitch centered "
                "on portable programs, applets, networked computing, and the idea that code could run wherever a "
                "compatible JVM existed.\n\n"
                "The web applet era faded, but Java survived because it became useful in servers, enterprise systems, "
                "banking, government software, development tools, and large organizations with long maintenance "
                "horizons. Its history is a case study in how a technology can outlive the trend that first made it "
                "famous."
            ),
        },
        {
            "heading": "The Java Virtual Machine",
            "body": (
                "The JVM is the runtime environment that executes Java bytecode. It handles memory management, "
                "garbage collection, class loading, security boundaries, runtime optimization, and just-in-time "
                "compilation.\n\n"
                "The JVM also supports languages beyond Java, including Kotlin, Scala, Groovy, and Clojure. That "
                "makes Java's platform larger than Java's syntax. A system can be part of the Java ecosystem even "
                "when some of its code is written in another JVM language."
            ),
        },
        {
            "heading": "Language model",
            "body": (
                "Java is class-based and strongly typed. Most programs are organized around classes, interfaces, "
                "packages, methods, and fields. The type system makes many relationships explicit at compile time, "
                "which can help large teams reason about code and refactor older systems.\n\n"
                "Modern Java has added features that reduce boilerplate, but the language still tends to favor clear "
                "structure over compact expression. That makes it readable in large codebases, while also making it "
                "feel verbose compared with languages such as Python, Kotlin, Go, or JavaScript."
            ),
        },
        {
            "heading": "Standard library",
            "body": (
                "Java includes a large standard library for collections, files, networking, concurrency, dates, "
                "security, text processing, reflection, and other everyday tasks. This library helped Java become a "
                "general platform rather than only a programming language.\n\n"
                "The standard library is one reason old Java projects can remain maintainable. A lot of basic "
                "functionality does not depend on a small third-party package that may disappear, change ownership, "
                "or become unsupported."
            ),
        },
        {
            "heading": "Tooling",
            "body": (
                "Java development is usually supported by mature tooling: compilers, debuggers, profilers, test "
                "runners, dependency managers, build systems, static analysis tools, and integrated development "
                "environments. Maven and Gradle are the most common build tools in modern Java projects.\n\n"
                "This tooling can feel heavy, but it is one of Java's durable advantages. Large organizations often "
                "care less about elegance and more about repeatable builds, dependency visibility, test automation, "
                "and predictable deployment behavior."
            ),
        },
        {
            "heading": "Framework ecosystem",
            "body": (
                "The Java ecosystem includes major frameworks for web services, dependency injection, persistence, "
                "messaging, configuration, security, and cloud deployment. Spring is the dominant modern framework "
                "family, while Jakarta EE continues the older enterprise Java lineage.\n\n"
                "Other frameworks such as Quarkus and Micronaut respond to newer pressure from containers, fast "
                "startup expectations, lower memory budgets, and cloud-native deployment. This keeps Java in debate "
                "with newer backend stacks rather than leaving it frozen in older enterprise patterns."
            ),
        },
        {
            "heading": "Backend and enterprise use",
            "body": (
                "Java is common in backend services, internal business systems, payment infrastructure, financial "
                "platforms, logistics software, government systems, and other environments where long-term support "
                "matters. Many Java systems are not visible to ordinary users, but they sit behind websites, APIs, "
                "queues, databases, and administrative tools.\n\n"
                "Its enterprise reputation comes from this history. Supporters see durability, hiring depth, and "
                "operational maturity. Critics see bureaucracy, legacy architecture, and frameworks that can become "
                "larger than the problem they solve."
            ),
        },
        {
            "heading": "Android and mobile",
            "body": (
                "Java was a central language in Android development for many years. Android uses its own runtime and "
                "toolchain rather than a standard desktop/server JVM, but Java syntax and Java-like APIs shaped much "
                "of early Android application development.\n\n"
                "Kotlin later became a major Android language, but the Java legacy remains visible in old apps, "
                "libraries, build systems, and developer education. This is a useful example of how Java's influence "
                "can persist even when newer languages become preferred for new work."
            ),
        },
        {
            "heading": "Concurrency and performance",
            "body": (
                "Java has long supported multithreaded programming, synchronization primitives, executors, concurrent "
                "collections, and runtime optimization. The JVM can make hot code fast through just-in-time "
                "compilation, while garbage collection reduces some classes of memory management errors.\n\n"
                "Performance debates around Java are often specific to workload, runtime tuning, startup time, memory "
                "budget, and garbage collector behavior. Java can be fast in mature server environments, but it may "
                "not be the right default for small tools, cold-start-sensitive functions, or very constrained systems."
            ),
        },
        {
            "heading": "Strengths",
            "body": (
                "Java's strengths are durability, ecosystem size, tooling, documentation, hiring availability, static "
                "types, runtime maturity, and compatibility with old systems. These strengths matter most in projects "
                "that are expected to survive many years and many teams.\n\n"
                "The language also benefits from a large body of operational knowledge. Problems around logging, "
                "testing, dependency management, production monitoring, build automation, and deployment have been "
                "encountered many times before."
            ),
        },
        {
            "heading": "Criticism and tradeoffs",
            "body": (
                "Common criticism of Java focuses on verbosity, framework complexity, memory usage, ceremony, "
                "corporate influence, slow-moving legacy codebases, and the cultural weight of enterprise software. "
                "Some developers experience Java as reliable; others experience it as a maze of configuration and "
                "old abstractions.\n\n"
                "These criticisms are not only about syntax. They are often about the organizations and systems where "
                "Java is used: long-lived code, compliance requirements, large teams, old dependencies, and production "
                "risk that discourages radical rewrites."
            ),
        },
        {
            "heading": "Java and JavaScript",
            "body": (
                "Java and JavaScript are different languages with different histories, runtimes, syntax traditions, "
                "and dominant use cases. The similar names have caused confusion for decades.\n\n"
                "Java is commonly associated with the JVM, static typing, backend services, enterprise systems, and "
                "compiled bytecode. JavaScript is commonly associated with browsers, dynamic scripting, Node.js, and "
                "the web application ecosystem. They overlap in some server-side use cases, but they are not variants "
                "of each other."
            ),
        },
        {
            "heading": "Security and maintenance",
            "body": (
                "Java systems can be secure or insecure depending on dependency hygiene, runtime updates, framework "
                "configuration, input validation, authentication design, and operational practice. The scale of the "
                "ecosystem means that dependency management and vulnerability response are central maintenance tasks.\n\n"
                "Old Java systems often remain valuable because they still run important processes. That creates a "
                "maintenance problem: teams must preserve working software while modernizing dependencies, build "
                "pipelines, observability, and security assumptions."
            ),
        },
        {
            "heading": "Why Java still matters",
            "body": (
                "Java still matters because much of modern software is not new software. Banks, agencies, logistics "
                "companies, universities, telecom systems, payment providers, and internal business platforms often "
                "run code that must be maintained across decades, not months.\n\n"
                "This makes Java a useful subject for Anbloq's archive-first identity. It is a technology with visible "
                "history: old frameworks, long-lived production systems, migration debates, language evolution, "
                "licensing arguments, performance fights, and recurring claims that Java is either obsolete or more "
                "durable than its critics expect."
            ),
        },
        {
            "heading": "Discussion angles",
            "body": (
                "Useful Java discussions can focus on whether Java remains a strong backend default, whether Spring "
                "has become too dominant, how Java compares with Kotlin or Go, how much legacy code should be "
                "rewritten, and whether JVM performance still justifies the platform's complexity.\n\n"
                "Other debate angles include licensing and governance, dependency risk, enterprise architecture, "
                "cloud deployment, Android legacy code, teaching Java as a first language, and whether newer Java "
                "features are changing the language enough to matter."
            ),
        },
        {
            "heading": "Archive note",
            "body": (
                "On Anbloq, this page should stay as durable context, not as a trend post. Threads can argue about "
                "Java's future, alternatives, frameworks, licensing, performance, technical debt, and old production "
                "systems while the page keeps baseline information in one stable place.\n\n"
                "If Java debates revive years later, this page should still make the old arguments readable: what "
                "Java is, why it lasted, why people criticize it, and why organizations keep using it."
            ),
        },
    ],
}


def update_java_page(apps, schema_editor):
    page = apps.get_model("discussions", "Page")
    page.objects.update_or_create(
        slug=JAVA_PAGE["slug"],
        defaults={
            "title": JAVA_PAGE["title"],
            "topic": JAVA_PAGE["topic"],
            "summary": JAVA_PAGE["summary"],
            "facts": JAVA_PAGE["facts"],
            "sections": JAVA_PAGE["sections"],
            "published": True,
            "sort_order": 1,
        },
    )


def restore_short_java_page(apps, schema_editor):
    page = apps.get_model("discussions", "Page")
    page.objects.filter(slug=JAVA_PAGE["slug"]).update(
        summary=(
            "Java is a general-purpose programming language and software platform used for backend systems, "
            "enterprise applications, Android-era mobile development, build tools, and long-running services."
        ),
        facts=[
            {"label": "Type", "value": "Programming language and runtime platform"},
            {"label": "First released", "value": "1995"},
            {"label": "Created by", "value": "Sun Microsystems"},
            {"label": "Runtime", "value": "Java Virtual Machine"},
            {"label": "Ecosystem", "value": "OpenJDK, Maven, Gradle, Spring, Jakarta EE"},
        ],
        sections=[
            {
                "heading": "Overview",
                "body": (
                    "Java was designed around portability, object-oriented programming, and a managed runtime. "
                    "Code usually compiles to bytecode that runs on the Java Virtual Machine, which lets the same "
                    "program run across different operating systems when a compatible runtime is available."
                ),
            },
            {
                "heading": "Core ideas",
                "body": (
                    "The language emphasizes explicit types, class-based structure, garbage collection, and large "
                    "standard libraries. Its long-term strength is not novelty; it is the amount of infrastructure, "
                    "documentation, tooling, and institutional knowledge built around it."
                ),
            },
            {
                "heading": "Common uses",
                "body": (
                    "Java is common in backend services, financial systems, enterprise software, Android-related "
                    "codebases, data infrastructure, build systems, and older production systems that need stable "
                    "maintenance over many years."
                ),
            },
            {
                "heading": "Archive note",
                "body": (
                    "On Anbloq, a page like this should serve as durable context for discussions. Threads can argue "
                    "about Java's direction, alternatives, frameworks, or technical debt while the page keeps the "
                    "baseline information in one stable place."
                ),
            },
        ],
    )


class Migration(migrations.Migration):

    dependencies = [
        ("discussions", "0008_page"),
    ]

    operations = [
        migrations.RunPython(update_java_page, restore_short_java_page),
    ]
