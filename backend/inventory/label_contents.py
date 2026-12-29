"""What goes on the labels for label printers, from the entries and options of a request.

labels.py draws a label from its content. This module decides on the content, for the download on
the code page and for modules that print: it reads and checks the options, creates the label codes
and only does so once the labels can be drawn.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from openinvento.api_errors import ApiError, api_error, invalid_parameter

from .code_utils import (
    CONTENT_LABEL_CODE,
    CONTENTS,
    label_code_scan_url,
    printed_code,
    qr_code_value,
    scan_base_url,
)
from .label_codes import format_label_code, generate_label_code, get_or_create_label
from .labels import (
    DEFAULT_MEDIA,
    MAX_LABELS,
    MEDIA,
    LabelContent,
    LabelError,
    check_label,
    check_printable,
    normalized_name,
)
from .models import InventoryEntry, Label, LabelCodeGrouping


@dataclass(frozen=True)
class LabelOptions:
    media: str
    layout: str
    # Whether the entry's name is printed after the code.
    name: bool = False
    content: str = CONTENT_LABEL_CODE
    # None: the default of the entry's inventory.
    grouping: str | None = None


def read_label_options(data: Mapping, *, media: str | None = None) -> LabelOptions:
    """The print options of a request, checked.

    With media, the label size is fixed, as for a printer that has one tape in it, and the one in
    data doesn't count.
    """
    if media is None:
        media = data.get("media", DEFAULT_MEDIA)
    if not isinstance(media, str) or media not in MEDIA:
        raise invalid_parameter("media", allowed=list(MEDIA))
    layouts = MEDIA[media].layouts
    layout = data.get("layout", layouts[0])
    name = data.get("name", False)
    content = data.get("content", CONTENT_LABEL_CODE)
    grouping = data.get("grouping") or None
    if not isinstance(layout, str) or layout not in layouts:
        raise invalid_parameter("layout", allowed=list(layouts))
    if not isinstance(name, bool):
        raise invalid_parameter("name")
    if content not in CONTENTS:
        raise invalid_parameter("content", allowed=list(CONTENTS))
    if grouping is not None and grouping not in LabelCodeGrouping.values:
        raise invalid_parameter("grouping", allowed=list(LabelCodeGrouping.values))
    return LabelOptions(media, layout, name, content, grouping)


def read_label_uuids(data: Mapping) -> list:
    """The selected entries of a request: a list that isn't empty and not longer than MAX_LABELS."""
    uuids = data.get("uuids")
    if not isinstance(uuids, list) or not uuids:
        raise invalid_parameter("uuids")
    if len(uuids) > MAX_LABELS:
        raise invalid_parameter("uuids", max_items=MAX_LABELS)
    return uuids


def label_error(error: LabelError):
    """The 400 for a label that can't be rendered, with the characters when the font can't draw the name."""
    if error.code == ApiError.LABEL_NAME_UNPRINTABLE.code:
        return api_error(ApiError.LABEL_NAME_UNPRINTABLE, str(error), params={"characters": error.characters})
    return api_error(ApiError.LABEL_NOT_PRINTABLE, str(error))


def make_labels(
    entries: Iterable[InventoryEntry], options: LabelOptions, use_urls: bool, *, preview: bool = False
) -> list[LabelContent]:
    """What the labels show, one for each entry, in their order. render_label() draws them.

    The caller checks the access to the entries. Raises LabelError if a label can't be drawn, before
    any label code is created. With preview none is created: an entry without a label code gets a
    sample code, which has the same length, so the label has the real size.
    """
    entries = list(entries)
    if options.content == CONTENT_LABEL_CODE and entries and not preview:
        # Label codes are stored for good, so they are only created once the labels can be rendered:
        # every code has the same length, so a sample code shows whether the QR code fits, and the
        # names are checked for characters the font can't print.
        check_label(_sample(entries[0], options, use_urls), options.layout, options.media)
        for entry in entries if options.name else ():
            check_printable(normalized_name(entry.name), f"name of {entry.identifier}", code="label_name_unprintable")
        for entry in entries:
            get_or_create_label(entry)
    return [_content(entry, options, use_urls) for entry in entries]


def _content(entry: InventoryEntry, options: LabelOptions, use_urls: bool) -> LabelContent:
    """What one label shows: the QR code's value, the printed code and the name."""
    name = entry.name if options.name else ""
    if options.content == CONTENT_LABEL_CODE and not Label.objects.filter(entry=entry).exists():
        # Only in a preview: a sample code that is never stored.
        return _sample(entry, options, use_urls, name)
    return LabelContent(
        qr_code_value(entry, use_urls, options.content),
        printed_code(entry, options.content, options.grouping),
        name,
        label_code=options.content == CONTENT_LABEL_CODE,
    )


def _sample(entry: InventoryEntry, options: LabelOptions, use_urls: bool, name: str = "") -> LabelContent:
    """A label with a sample code that is never stored, as long as a real one, so it has the real size."""
    code = generate_label_code()
    value = label_code_scan_url(code) if use_urls and scan_base_url() else code
    grouping = options.grouping or entry.inventory.label_code_grouping
    return LabelContent(value, format_label_code(code, grouping), name, label_code=True)
