from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from account_auth.api_key_scopes import READ_WRITE
from account_auth.authentication import StandardOrAPIKeyAuthMixin

from .models import Loan
from .serializers import LoanSerializer


class LoanViewSet(StandardOrAPIKeyAuthMixin, viewsets.ModelViewSet):
    api_key_scope = READ_WRITE
    serializer_class = LoanSerializer
    permission_classes = (IsAuthenticated,)

    def get_queryset(self):
        return Loan.objects.filter(
            lent_by=self.request.user,
            entry__inventory__users=self.request.user,
        ).select_related("entry", "lent_by")

    def perform_create(self, serializer):
        serializer.save(lent_by=self.request.user)

    @action(detail=True, methods=("post",), url_path="return")
    def return_loan(self, request, pk=None):
        loan = self.get_object()
        if loan.returned_at is None:
            loan.returned_at = timezone.now()
            loan.save(update_fields=("returned_at",))
        return Response(LoanSerializer(loan, context={"request": request}).data)
