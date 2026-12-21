import re

TAG_NAME_MAX_LENGTH = 60

# A hashtag starts after whitespace or punctuation (not inside words or HTML
# entities like &#39;) and must contain at least one letter, so "#1" stays text.
HASHTAG_PATTERN = re.compile(
    r"(?<![\w&#/])#((?=[\w-]*[^\W\d_])[\w-]{1,%d})" % TAG_NAME_MAX_LENGTH
)


def extract_hashtags(text):
    """Return unique hashtag names from text, in order of first appearance."""
    names = []
    seen = set()
    for match in HASHTAG_PATTERN.finditer(text or ""):
        name = match.group(1).strip("-")
        if name and name.lower() not in seen:
            seen.add(name.lower())
            names.append(name)
    return names
