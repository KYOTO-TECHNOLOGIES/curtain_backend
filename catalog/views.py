from django.db.models import Q
from django.http import FileResponse, Http404
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticatedOrReadOnly

from .models import WorkType, FabricType, Model, CatalogItem, MotorType, ChargeTemplate
from .serializers import (
    WorkTypeSerializer,
    FabricTypeSerializer,
    ModelSerializer,
    CatalogItemSerializer,
    MotorTypeSerializer,
    ChargeTemplateSerializer,
)


class WorkTypeViewSet(viewsets.ModelViewSet):
    queryset = WorkType.objects.prefetch_related("motors", "charges").all()
    serializer_class = WorkTypeSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]
    pagination_class = None  # small reference list for dropdowns

    def get_queryset(self):
        qs = super().get_queryset()
        search = self.request.query_params.get('search', '')
        if search:
            qs = qs.filter(name__icontains=search)
        pricing_unit = self.request.query_params.get('pricing_unit')
        if pricing_unit:
            qs = qs.filter(pricing_unit=pricing_unit)
        feature = self.request.query_params.get('feature')
        if feature:
            qs = qs.filter(**{f"features__{feature}": True})
        return qs


class FabricTypeViewSet(viewsets.ModelViewSet):
    queryset = FabricType.objects.select_related("work_type").all()
    serializer_class = FabricTypeSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]
    pagination_class = None

    def get_queryset(self):
        qs = super().get_queryset()
        params = self.request.query_params
        work_type = params.get('work_type')
        if work_type:
            qs = qs.filter(work_type_id=work_type)
        search = params.get('search', '')
        if search:
            qs = qs.filter(
                Q(name__icontains=search) |
                Q(work_type__name__icontains=search)
            )
        return qs


class ModelViewSet(viewsets.ModelViewSet):
    queryset = Model.objects.select_related("work_type", "fabric_type", "fabric_type__work_type").all()
    serializer_class = ModelSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]
    pagination_class = None

    def get_queryset(self):
        qs = super().get_queryset()
        params = self.request.query_params
        fabric_type = params.get('fabric_type')
        if fabric_type:
            qs = qs.filter(fabric_type_id=fabric_type)
        work_type = params.get('work_type')
        if work_type:
            qs = qs.filter(Q(work_type_id=work_type) | Q(work_type__isnull=True, fabric_type__work_type_id=work_type))
        search = params.get('search', '')
        if search:
            qs = qs.filter(
                Q(name__icontains=search) |
                Q(work_type__name__icontains=search)
            )
        return qs


class CatalogItemViewSet(viewsets.ModelViewSet):
    queryset = CatalogItem.objects.select_related(
        "model", "model__work_type", "model__fabric_type", "model__fabric_type__work_type"
    ).all()
    serializer_class = CatalogItemSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]
    pagination_class = None

    @action(detail=True, methods=['get'])
    def image(self, request, pk=None):
        photo = self.get_object().image
        if not photo:
            raise Http404('This option has no image.')
        try:
            stream = photo.open('rb')
        except FileNotFoundError:
            raise Http404('The option image is unavailable.')
        return FileResponse(stream, filename=photo.name, headers={
            'Cache-Control': 'no-cache', 'X-Content-Type-Options': 'nosniff',
        })

    def get_queryset(self):
        qs = super().get_queryset()
        params = self.request.query_params
        model = params.get('model')
        if model:
            qs = qs.filter(model_id=model)
        fabric_type = params.get('fabric_type')
        if fabric_type:
            qs = qs.filter(model__fabric_type_id=fabric_type)
        work_type = params.get('work_type')
        if work_type:
            qs = qs.filter(Q(model__work_type_id=work_type) | Q(model__work_type__isnull=True, model__fabric_type__work_type_id=work_type))
        search = params.get('search', '')
        if search:
            qs = qs.filter(
                Q(name__icontains=search) |
                Q(model__name__icontains=search)
            )
        return qs


class MotorTypeViewSet(viewsets.ModelViewSet):
    queryset = MotorType.objects.all()
    serializer_class = MotorTypeSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]
    pagination_class = None

    def get_queryset(self):
        qs = super().get_queryset()
        params = self.request.query_params
        search = params.get('search', '')
        if search:
            qs = qs.filter(name__icontains=search)
        work_type_id = params.get('work_type')
        if work_type_id:
            work_type = WorkType.objects.filter(pk=work_type_id).first()
            features = work_type.features if work_type and isinstance(work_type.features, dict) else {}
            if not work_type or not features.get("motor"):
                return MotorType.objects.none()
            return work_type.motors.all()
        return qs


class ChargeTemplateViewSet(viewsets.ModelViewSet):
    queryset = ChargeTemplate.objects.all()
    serializer_class = ChargeTemplateSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]
    pagination_class = None

    def get_queryset(self):
        qs = super().get_queryset()
        params = self.request.query_params
        search = params.get('search', '')
        if search:
            qs = qs.filter(name__icontains=search)
        unit = params.get('unit')
        if unit:
            qs = qs.filter(unit=unit)
        kind = params.get('kind')
        if kind:
            qs = qs.filter(kind=kind)
        work_type_id = params.get('work_type')
        if work_type_id:
            work_type = WorkType.objects.filter(pk=work_type_id).first()
            features = work_type.features if work_type and isinstance(work_type.features, dict) else {}
            if not work_type or (not features.get("charges") and not features.get("pelmet")):
                return ChargeTemplate.objects.none()
            qs = work_type.charges.all()
            if not features.get("charges"):
                qs = qs.filter(kind="pelmet")
            elif not features.get("pelmet"):
                qs = qs.exclude(kind="pelmet")
            if search:
                qs = qs.filter(name__icontains=search)
            if unit:
                qs = qs.filter(unit=unit)
            if kind:
                qs = qs.filter(kind=kind)
        return qs
