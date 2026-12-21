from dataclasses import dataclass

from django.conf import settings
from django.utils.translation import gettext_lazy as _
from billing.entitlements import user_has_premium


@dataclass(frozen=True)
class LibraryPlan:
    key: str
    label: str
    storage_bytes: int
    max_file_bytes: int
    trash_days: int


PLAN_LABELS = {
    "premium": _("Premium storage"),
}


def get_plan(plan_key):
    key = plan_key
    values = settings.ANBLOQ_LIBRARY_PLANS[key]
    return LibraryPlan(
        key=key,
        label=PLAN_LABELS[key],
        storage_bytes=values["storage_bytes"],
        max_file_bytes=values["max_file_bytes"],
        trash_days=values["trash_days"],
    )


def get_user_plan(user):
    if user_has_premium(user):
        return get_plan("premium")
    return LibraryPlan("free", _("Premium required"), 0, 0, 30)
