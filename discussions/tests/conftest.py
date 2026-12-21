import pytest


def pytest_collection_modifyitems(items):
    skip = pytest.mark.skip(
        reason="Wikipedia import is POST+login; covered in knowledge/tests.py"
    )
    skip_names = {
        "test_knowledge_import_uses_interface_language",
        "test_knowledge_article_click_creates_page_and_redirects",
    }
    for item in items:
        if item.name in skip_names:
            item.add_marker(skip)
