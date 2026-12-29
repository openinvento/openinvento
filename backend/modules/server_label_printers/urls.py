from django.urls import path

from .views import (
    ManagePrintersView,
    ManagePrinterView,
    PrintersView,
    PrintView,
    TestLabelView,
)

urlpatterns = [
    # For every member of the inventory.
    path("printers/", PrintersView.as_view(), name="server-label-printers"),
    path("printers/<uuid:printer_uuid>/print/", PrintView.as_view(), name="server-label-printers-print"),
    # For instance administrators.
    path("manage/", ManagePrintersView.as_view(), name="server-label-printers-manage"),
    path("manage/<uuid:printer_uuid>/", ManagePrinterView.as_view(), name="server-label-printers-manage-one"),
    path("manage/<uuid:printer_uuid>/test/", TestLabelView.as_view(), name="server-label-printers-test"),
]
