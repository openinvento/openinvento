import uuid
from collections.abc import Mapping

from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from account_auth.models import InstanceSettings
from account_auth.permissions import IsInstanceAdmin
from inventory.code_utils import label_code_scan_url, scan_base_url
from inventory.label_codes import format_label_code, generate_label_code
from inventory.label_contents import (
    label_error,
    make_labels,
    read_label_options,
    read_label_uuids,
)
from inventory.labels import MEDIA, LabelContent, LabelError, render_label
from inventory.models import Inventory
from inventory.params import validate_inventory_uuid_param
from inventory.views import InventoryScopedAPIView, SelectedEntriesMixin
from openinvento.api_errors import (
    ApiError,
    api_error,
    invalid_parameter,
    required_parameter,
)

from .models import LabelPrinter
from .problems import Problem
from .webhook import check_url, label_payload, send_labels

# Printers of one inventory. Far more than anybody sets up, and it keeps the list for members short.
MAX_PRINTERS = 20
MAX_SECRET_LENGTH = 200


def _mapping(data):
    # A JSON body can also be a list or a plain value, which has no fields to read.
    if not isinstance(data, Mapping):
        raise api_error(ApiError.VALIDATION_ERROR)
    return data


def _inventory_param(value):
    inventory_uuid = validate_inventory_uuid_param(value)
    if inventory_uuid is None:
        raise required_parameter("inventory")
    return inventory_uuid


def printer_data(printer, *, manage=False):
    """A printer for the API. Members get no more than its name and label size."""
    data = {"uuid": str(printer.uuid), "name": printer.name, "media": printer.media}
    if manage:
        data.update(
            driver=printer.driver,
            url=_readable_url(printer),
            has_secret=bool(printer.encrypted_secret),
            verify_ssl=printer.verify_ssl,
        )
    return data


def _readable_url(printer):
    try:
        return printer.url
    except Exception:
        # Stored with another SECRET_KEY. An empty field shows that it has to be entered again.
        return ""


def _read_fields(data, inventory, printer=None):
    """The fields of a printer from a request, checked. For a change, only the ones that were sent."""
    fields = {}
    if printer is None or "name" in data:
        name = data.get("name")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
            raise invalid_parameter("name")
        taken = LabelPrinter.objects.filter(inventory=inventory, name=name.strip())
        if taken.exclude(pk=printer.pk if printer else None).exists():
            raise invalid_parameter("name", problem="taken")
        fields["name"] = name.strip()
    if printer is None or "media" in data:
        media = data.get("media")
        if not isinstance(media, str) or media not in MEDIA:
            raise invalid_parameter("media", allowed=list(MEDIA))
        fields["media"] = media
    if printer is None or "url" in data:
        try:
            check_url(data.get("url"))
        except Problem as problem:
            raise invalid_parameter("url", problem=problem.code) from None
        fields["url"] = data["url"]
    if "secret" in data:
        secret = data["secret"]
        if not isinstance(secret, str) or len(secret) > MAX_SECRET_LENGTH:
            raise invalid_parameter("secret")
        fields["secret"] = secret
    if "verify_ssl" in data:
        verify_ssl = data["verify_ssl"]
        if not isinstance(verify_ssl, bool):
            raise invalid_parameter("verify_ssl")
        fields["verify_ssl"] = verify_ssl
    return fields


class PrintersView(InventoryScopedAPIView):
    """The printers of ?inventory=<uuid> for its members: names and label sizes, no addresses."""

    def get(self, request):
        inventory = get_object_or_404(self.get_accessible_inventories(), pk=_inventory_param(request.query_params.get("inventory")))
        printers = LabelPrinter.objects.filter(inventory=inventory)
        return Response({"printers": [printer_data(printer) for printer in printers]})


class PrintView(SelectedEntriesMixin, InventoryScopedAPIView):
    """Print labels for entries on a printer of their inventory. Every member may.

    Takes what the label download takes (uuids, layout, name, content, grouping), but the label size
    is the one in the printer. All labels are rendered first, so nothing is sent if one can't be
    drawn. The answer says how many labels the receiver took: {"sent", "total", "problem"}. It took
    them when it answered with 2xx; whether a label came out of the printer, the server can't know.
    """

    def post(self, request, printer_uuid):
        data = _mapping(request.data)
        printer = get_object_or_404(LabelPrinter, pk=printer_uuid, inventory__in=self.get_accessible_inventories())
        # A label size that a later version doesn't know any more: the printer has to be set up again.
        if printer.media not in MEDIA:
            raise invalid_parameter("media", allowed=list(MEDIA))
        options = read_label_options(data, media=printer.media)
        entries, invalid_uuids = self.selected_entries(read_label_uuids(data))
        # A printer belongs to one inventory and prints nothing of another one.
        invalid_uuids += [str(entry.uuid) for entry in entries if entry.inventory_id != printer.inventory_id]
        if invalid_uuids:
            raise api_error(ApiError.INACCESSIBLE_ITEMS, params={"uuids": invalid_uuids})

        use_urls = InstanceSettings.get_solo().qr_codes_include_url
        try:
            contents = make_labels(entries, options, use_urls)
            labels = []
            for content in contents:
                try:
                    labels.append(render_label(content, options.layout, options.media))
                except LabelError as error:
                    # Several labels: say which one failed.
                    raise LabelError(f"{content.identifier}: {error}", code=error.code, characters=error.characters) from error
        except LabelError as error:
            raise label_error(error) from error

        job = uuid.uuid4()
        payloads = [
            label_payload(printer, job, position, len(entries), content, label, options.layout, entry=entry)
            for position, (entry, content, label) in enumerate(zip(entries, contents, labels, strict=True), start=1)
        ]
        return Response(send_labels(printer, payloads).as_dict())


class ManagePrintersView(APIView):
    """Printers of an inventory with their addresses, and new ones. Signed-in instance administrators only."""

    permission_classes = (IsAuthenticated, IsInstanceAdmin)

    def get(self, request):
        inventory = get_object_or_404(Inventory, pk=_inventory_param(request.query_params.get("inventory")))
        printers = LabelPrinter.objects.filter(inventory=inventory)
        return Response({"printers": [printer_data(printer, manage=True) for printer in printers]})

    def post(self, request):
        data = _mapping(request.data)
        inventory = get_object_or_404(Inventory, pk=_inventory_param(data.get("inventory")))
        if LabelPrinter.objects.filter(inventory=inventory).count() >= MAX_PRINTERS:
            raise invalid_parameter("inventory", max_items=MAX_PRINTERS)
        fields = _read_fields(data, inventory)
        printer = LabelPrinter(inventory=inventory, **fields)
        printer.save()
        return Response(printer_data(printer, manage=True), status=201)


class ManagePrinterView(APIView):
    permission_classes = (IsAuthenticated, IsInstanceAdmin)

    def patch(self, request, printer_uuid):
        printer = get_object_or_404(LabelPrinter, pk=printer_uuid)
        for name, value in _read_fields(_mapping(request.data), printer.inventory, printer).items():
            setattr(printer, name, value)
        printer.save()
        return Response(printer_data(printer, manage=True))

    def delete(self, request, printer_uuid):
        get_object_or_404(LabelPrinter, pk=printer_uuid).delete()
        return Response(status=204)


class TestLabelView(APIView):
    """Send one label with a sample code to a printer, to try its setup. Nothing is stored."""

    permission_classes = (IsAuthenticated, IsInstanceAdmin)

    def post(self, request, printer_uuid):
        printer = get_object_or_404(LabelPrinter, pk=printer_uuid)
        if printer.media not in MEDIA:
            raise invalid_parameter("media", allowed=list(MEDIA))
        layout = MEDIA[printer.media].layouts[0]
        # As long as a real label code, so the test label has the size of a real label.
        code = generate_label_code()
        use_urls = InstanceSettings.get_solo().qr_codes_include_url and scan_base_url()
        content = LabelContent(
            label_code_scan_url(code) if use_urls else code,
            format_label_code(code, printer.inventory.label_code_grouping),
            label_code=True,
        )
        try:
            label = render_label(content, layout, printer.media)
        except LabelError as error:
            raise label_error(error) from error
        payload = label_payload(printer, uuid.uuid4(), 1, 1, content, label, layout)
        return Response(send_labels(printer, [payload]).as_dict())
