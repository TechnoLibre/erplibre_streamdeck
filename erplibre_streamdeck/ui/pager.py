# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""Paging of a list of items over the keys of a page."""


def paging(count, slots, offset):
    """How `count` items fill the keys `slots` from item `offset`:
    (item keys, MORE key or None, first item shown, page index, page
    count). MORE takes the last slot only when the items do not fit;
    an offset past the end starts again at 0."""
    slots = list(slots)
    if count <= len(slots) or len(slots) < 2:
        return slots, None, 0, 0, 1
    keys, more = slots[:-1], slots[-1]
    per = len(keys)
    pages = -(-count // per)
    first = offset if 0 <= offset < count else 0
    first -= first % per
    return keys, more, first, first // per, pages


def next_offset(count, slots, offset):
    """The offset MORE leads to: the next page, the first after the
    last."""
    keys, more, first, _, _ = paging(count, slots, offset)
    if more is None:
        return 0
    following = first + len(keys)
    return following if following < count else 0
