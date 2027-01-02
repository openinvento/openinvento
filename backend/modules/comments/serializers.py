from rest_framework import serializers

from .models import EntryComment


class EntryCommentSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source="author.name", read_only=True)
    author_username = serializers.CharField(source="author.username", read_only=True)
    photo_url = serializers.SerializerMethodField()
    photo = serializers.ImageField(required=False, allow_null=True, write_only=True)
    can_manage = serializers.SerializerMethodField()

    class Meta:
        model = EntryComment
        fields = ("uuid", "entry", "author", "author_name", "author_username", "body", "photo", "photo_url", "created_at", "updated_at", "can_manage")
        read_only_fields = ("uuid", "author", "created_at", "updated_at")

    def get_photo_url(self, comment):
        if not comment.photo:
            return None
        request = self.context.get("request")
        url = f"/media/{comment.photo.name}"
        return request.build_absolute_uri(url) if request else url

    def get_can_manage(self, comment):
        user = self.context["request"].user
        return user.is_staff or comment.author_id == user.pk
