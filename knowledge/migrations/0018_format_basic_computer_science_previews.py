from importlib import import_module

from django.db import migrations
from django.utils import timezone

from ._mathematics import Article, read_subject_areas, render_article


# Descriptions also appear in search results and metadata. Keep notation in the article body.
SUMMARIES = {
    "adjacent-pair-iteration": (
        "Adjacent pairs describe transitions between neighboring values. Count them by looking at the gaps between items.",
        r"A sequence of \(n\) items has \(\max(n-1,0)\) adjacent pairs. An empty sequence and a singleton both have none.",
    ),
    "choose-k-unordered": (
        "Count selections of distinct items without assigning an order to the chosen group.",
        r"The binomial coefficient \(\binom nk=n!/(k!(n-k)!)\) counts selections of \(k\) distinct items from \(n\), with \(0\le k\le n\).",
    ),
    "forest-and-tree-edge-count": (
        "Count edges in a forest by adding the edge counts of its disjoint tree components.",
        r"Each nonempty tree with \(n\) vertices has \(n-1\) edges. Rooting it assigns one parent edge to each vertex other than the root.",
    ),
    "unsigned-range-for-width": (
        "Find the smallest and largest unsigned integers a field of a given bit width can hold.",
        r"A field of \(w\) bits has \(2^w\) possible patterns. Interpreted as unsigned integers, they represent zero through \(2^w-1\).",
    ),
    "twos-complement-reading": (
        "Read a signed binary number using the negative weight of its high bit and the positive weights of the other positions.",
        r"In a \(w\)-bit two's-complement field, the high bit carries weight \(-2^{w-1}\).",
    ),
    "address-bits-and-memory-size": (
        "Calculate the number of addressable positions from the address width and the storage unit per position.",
        r"An address of width \(w\) bits provides at most \(2^w\) distinct address patterns.",
    ),
    "numerics-fixed-point-iteration-by-example": (
        "Find a value left unchanged by a function and trace how repeated evaluation can approach it.",
        r"A fixed point of a function \(g\) satisfies \(g(x)=x\). Convergence also depends on how the function acts away from that point.",
    ),
    "neural-relu-before-and-after-zero": (
        "A rectified linear unit outputs zero for negative inputs and preserves nonnegative inputs.",
        r"The activation is \(f(x)=\max(0,x)\). Its two linear pieces meet at zero.",
    ),
    "graphics-rotating-a-point-by-ninety-degrees": (
        "Follow a counterclockwise quarter turn around the origin in coordinates with the x-axis pointing right and the y-axis pointing up.",
        r"The rotation sends \((x,y)\) to \((-y,x)\). In particular, the positive x-axis moves to the positive y-axis.",
    ),
    "graphics-opacity-and-source-over": (
        "Blend a partially opaque foreground over an opaque background using compatible linear color values.",
        r"For foreground opacity \(\alpha\), multiply the foreground color by \(\alpha\) and the background color by \(1-\alpha\), then add.",
    ),
    "graphics-simplified-ray-parameter": (
        "Write a ray using its origin and direction, and interpret its parameter in scene coordinates.",
        r"The point at parameter \(t\ge0\) is \(p(t)=o+td\), where \(o\) is the origin and \(d\) is a nonzero direction.",
    ),
    "coding-fixed-length-code-for-small-alphabet": (
        "Choose how many bits per symbol a fixed-length binary code needs for a small alphabet.",
        r"A binary field of width \(k\) can encode at most \(2^k\) distinct symbols because each position has two possible values.",
    ),
    "coding-kraft-sum-on-three-lengths": (
        "Check whether three codeword lengths can fit a binary prefix tree by adding their shares of the tree.",
        r"For a binary prefix code with lengths \(\ell_j\), the Kraft sum satisfies \(\sum_j 2^{-\ell_j}\le1\).",
    ),
    "coding-entropy-of-a-fair-bit": (
        "Calculate the Shannon entropy of a fair bit and compare it with the entropy of a source that always returns the same value.",
        r"For positive outcome probabilities \(p_j\), entropy is \(H=-\sum_j p_j\log_2 p_j\), measured in bits.",
    ),
    "coding-surprise-of-a-rare-symbol": (
        "Compare how much information two observed symbols convey under the same probability model.",
        r"For an observed symbol of probability \(p>0\), its information is \(-\log_2 p\) bits.",
    ),
    "signal-minimum-distance-and-error-detection": (
        "Use the closest pair of valid codewords to determine how many flipped bits a code is guaranteed to detect.",
        r"A code with minimum Hamming distance \(d\) detects every error pattern affecting between one and \(d-1\) bit positions.",
    ),
    "quantum-x-gate-on-basis-states": (
        "The X gate exchanges the two computational basis states and swaps their amplitudes in a superposition.",
        r"Its basis action is \(X\lvert0\rangle=\lvert1\rangle\) and \(X\lvert1\rangle=\lvert0\rangle\).",
    ),
    "quantum-z-gate-changes-one-phase": (
        "The Z gate reverses the sign of the one-state amplitude while keeping the zero-state amplitude.",
        r"The gate satisfies \(Z\lvert0\rangle=\lvert0\rangle\) and \(Z\lvert1\rangle=-\lvert1\rangle\).",
    ),
    "quantum-hadamard-from-zero-and-one": (
        "Follow how the Hadamard gate sends the two computational basis states to their normalized sum and difference.",
        r"The action is \(H\lvert0\rangle=(\lvert0\rangle+\lvert1\rangle)/\sqrt2\) and \(H\lvert1\rangle=(\lvert0\rangle-\lvert1\rangle)/\sqrt2\).",
    ),
    "quantum-swap-gate-on-two-labels": (
        "The SWAP gate exchanges the two qubit positions and applies the same permutation to every basis amplitude.",
        r"On a computational basis state, \(\operatorname{SWAP}\lvert a b\rangle=\lvert b a\rangle\).",
    ),
    "quantum-state-vector-size-under-doubling": (
        "Count the amplitudes in a full state vector and calculate how adding one qubit changes its storage cost.",
        r"A full state vector for \(n\) qubits has \(2^n\) entries, one for each computational basis label.",
    ),
}


def format_previews(apps, schema_editor):
    initial = import_module(".0015_basic_computer_science", __package__)
    expansion = import_module(".0016_expand_basic_computer_science", __package__)
    completion = import_module(".0017_complete_basic_computer_science_collection", __package__)
    areas = [
        area
        for directory in (initial.DATA, expansion.DATA, completion.DATA)
        for area in read_subject_areas(directory)
    ]
    identities = expansion.earlier_articles(areas)
    articles = {article.slug: article for area in areas for article in area.articles}
    selected = {
        identity: slug for identity, slug in identities.items() if slug in SUMMARIES
    }
    database = schema_editor.connection.alias
    pages = apps.get_model("knowledge", "Page").objects.using(database)
    topics = apps.get_model("knowledge", "KnowledgeTopic").objects.using(database)
    old_editions = pages.filter(
        article_language="en", author_id__isnull=True, published_revision_id__isnull=True,
        knowledge_topic__group__forum__slug=initial.FORUM_SLUG,
        knowledge_topic__number__in=[number for _, number in selected],
    ).select_related("knowledge_topic__group")
    now = timezone.now()
    for page in old_editions:
        topic = page.knowledge_topic
        slug = selected.get((topic.group.slug, topic.number))
        if not slug or page.summary != articles[slug].summary:
            continue
        summary, introduction = SUMMARIES[slug]
        rendered = render_article(Article(slug, page.title, summary, [introduction], ()), {})
        updated = pages.filter(pk=page.pk, summary=page.summary, content_html=page.content_html).update(
            summary=summary, content_html=f"{rendered}\n{page.content_html}", updated_at=now,
        )
        if updated:
            topics.filter(pk=topic.pk, subjects=page.summary).update(subjects=summary)


class Migration(migrations.Migration):
    dependencies = [("knowledge", "0017_complete_basic_computer_science_collection")]
    operations = [migrations.RunPython(format_previews, migrations.RunPython.noop)]
