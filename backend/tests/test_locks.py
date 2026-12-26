"""There is one way to lock a row: ``app/parties/locks.py``."""

import re

from tests.conftest import BACKEND

LOCKS = "app/parties/locks.py"
# What takes the lock of a row: by hand, or a statement that writes past the row
# the rule gave.
FORMS = re.compile(
    r"with_for_update|FOR\s+(NO\s+KEY\s+)?UPDATE|pg_advisory"
    r"|\b(update|delete)\(\s*Party\b|UPDATE\s+parties|DELETE\s+FROM\s+parties",
    re.IGNORECASE,
)


def _of_code(text: str) -> list[str]:
    """The forms found, comments and docstrings aside: they tell of locks."""
    text = re.sub(r'"""(?!SELECT|UPDATE|DELETE).*?"""', "", text, flags=re.DOTALL)
    text = re.sub(r"#.*", "", text)
    return [found.group(0) for found in FORMS.finditer(text)]


def test_a_row_is_locked_in_one_place() -> None:
    """Changed by MX-18: and the starter set, by a number; by MX-19: and the files that
    are left; by MX-15: and the feed of comms, and a guest; by MX-16: and a message to a
    host."""
    found = {
        str(path.relative_to(BACKEND)): _of_code(path.read_text(encoding="utf-8"))
        for path in sorted((BACKEND / "app").rglob("*.py"))
    }
    assert {name: forms for name, forms in found.items() if forms} == {
        LOCKS: [*["with_for_update"] * 6, "pg_advisory", "pg_advisory"]
    }


def test_another_way_is_seen() -> None:
    """The defects the walk above must catch, planted."""
    for planted in (
        "query.with_for_update()",
        'text("SELECT 1 FROM parties FOR UPDATE")',
        'text("select 1 from parties for no key update")',
        "delete(Party).where(Party.id == x)",
        "sa.update( Party )",
        'text("UPDATE parties SET name = 1")',
        "func.pg_advisory_xact_lock(1)",
    ):
        assert len(_of_code(planted)) == 1, planted
    for told in ('"""takes it by with_for_update"""', "# FOR UPDATE", "update(User)"):
        assert _of_code(told) == [], told
