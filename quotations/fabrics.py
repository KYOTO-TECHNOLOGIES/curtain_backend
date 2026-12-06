import uuid

from django.db import transaction
from django.db.models import Q
from django.http import FileResponse
from django.urls import reverse
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import FabricPhoto, SurfaceFabric
from users.access import is_salesman, quotation_access


def accessible_fabric_photos(user):
    queryset = FabricPhoto.objects.all()
    if is_salesman(user):
        queryset = queryset.filter(
            Q(uploaded_by=user, fabrics__isnull=True)
            | quotation_access(user, 'fabrics__spec__surface__area__quotation__')
        ).distinct()
    return queryset


class FabricPhotoSerializer(serializers.ModelSerializer):
    image = serializers.ImageField(write_only=True)
    url = serializers.SerializerMethodField()

    class Meta:
        model = FabricPhoto
        fields = ['id', 'image', 'url']
        read_only_fields = ['id', 'url']

    def get_url(self, obj):
        return reverse('fabric-photo-detail', args=[obj.pk])

    def validate_image(self, value):
        from PIL import Image

        if value.size > 10 * 1024 * 1024:
            raise serializers.ValidationError('Choose a photo no larger than 10 MB.')
        formats = {'JPEG': ('jpg', 'image/jpeg'), 'PNG': ('png', 'image/png'), 'WEBP': ('webp', 'image/webp')}
        with Image.open(value) as image:
            if image.format not in formats:
                raise serializers.ValidationError('Choose a JPG, PNG, or WebP photo.')
            if image.width * image.height > 40_000_000:
                raise serializers.ValidationError('Choose a photo smaller than 40 megapixels.')
            extension, mime_type = formats[image.format]
            image.verify()
        value.seek(0)
        value.name = f'{uuid.uuid4().hex}.{extension}'
        value.content_type = mime_type
        return value


class FabricPhotoViewSet(mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = FabricPhotoSerializer

    def get_queryset(self):
        return accessible_fabric_photos(self.request.user)

    def perform_create(self, serializer):
        serializer.save(uploaded_by=self.request.user, mime_type=serializer.validated_data['image'].content_type)

    def retrieve(self, request, *args, **kwargs):
        photo = self.get_object()
        return FileResponse(photo.image.open('rb'), content_type=photo.mime_type,
                            headers={'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        photo = self.get_object()
        photo = FabricPhoto.objects.select_for_update().get(pk=photo.pk)
        if photo.fabrics.exists():
            return Response({'detail': 'This photo is used in a quotation.'}, status=status.HTTP_409_CONFLICT)
        storage, name = photo.image.storage, photo.image.name
        photo.delete()
        transaction.on_commit(lambda: storage.delete(name))
        return Response(status=status.HTTP_204_NO_CONTENT)


class SurfaceFabricSerializer(serializers.ModelSerializer):
    photo_url = serializers.SerializerMethodField()

    class Meta:
        model = SurfaceFabric
        fields = ['id', 'code', 'name', 'photo', 'photo_url', 'sort_order']

    def get_photo_url(self, obj):
        return reverse('fabric-photo-detail', args=[obj.photo_id]) if obj.photo_id else None


class SurfaceFabricInputSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=200, required=False, allow_blank=True, default='')
    name = serializers.CharField(max_length=200, required=False, allow_blank=True, default='')
    photo = serializers.PrimaryKeyRelatedField(queryset=FabricPhoto.objects.none(), required=False, allow_null=True)

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get('request')
        if request and request.user.is_authenticated:
            fields['photo'].queryset = accessible_fabric_photos(request.user)
        return fields

    def validate(self, data):
        if not data.get('code') and not data.get('name') and not data.get('photo'):
            raise serializers.ValidationError('Add a fabric code, name, or photo, or remove the empty fabric.')
        return data
