from django.contrib import admin

from .models import CatalogItem, ChargeTemplate, FabricType, Model, MotorType, WorkType


@admin.register(WorkType)
class WorkTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "pricing_unit")
    search_fields = ("name",)
    filter_horizontal = ("motors", "charges")


@admin.register(FabricType)
class FabricTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "work_type")
    list_filter = ("work_type",)
    search_fields = ("name",)


@admin.register(Model)
class ModelAdmin(admin.ModelAdmin):
    list_display = ("name", "work_type")
    list_filter = ("work_type",)
    exclude = ('fabric_type',)
    search_fields = ("name",)


@admin.register(CatalogItem)
class CatalogItemAdmin(admin.ModelAdmin):
    list_display = ("name", "model", "price_per_unit")
    search_fields = ("name",)


@admin.register(MotorType)
class MotorTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "price_per_m2", "pricing_unit")
    list_filter = ("pricing_unit",)
    search_fields = ("name",)


@admin.register(ChargeTemplate)
class ChargeTemplateAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "price", "unit")
    list_filter = ("kind", "unit")
    search_fields = ("name",)
