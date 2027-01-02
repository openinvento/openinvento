from django.urls import path

from .views import EntryCommentDetailView, EntryCommentListCreateView

urlpatterns = [
    path("", EntryCommentListCreateView.as_view(), name="entry-comments"),
    path("<uuid:uuid>/", EntryCommentDetailView.as_view(), name="entry-comment-detail"),
]
