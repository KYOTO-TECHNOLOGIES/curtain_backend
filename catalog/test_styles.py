from django.contrib.auth import get_user_model
from django.apps import apps
from django.db import connection
from importlib import import_module
from types import SimpleNamespace
from rest_framework.test import APITestCase
from .models import WorkType, FabricType, Model, CatalogItem


class StyleCatalogueTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(email='styles@example.test')
        cls.scope = WorkType.objects.create(name='Curtains')
        cls.other_scope = WorkType.objects.create(name='Tracks')

    def setUp(self):
        self.client.force_authenticate(self.user)

    def test_create_style_directly_under_scope_and_option_under_style(self):
        response = self.client.post('/api/catalog/styles/', {'name': 'Wave', 'work_type': self.scope.pk}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['work_type'], self.scope.pk)
        style_id = response.data['id']
        response = self.client.post('/api/catalog/options/', {'name': 'Linen', 'model': style_id, 'price_per_unit': '25'}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['work_type'], self.scope.pk)
        self.assertEqual(response.data['model_name'], 'Wave')

    def test_styles_and_options_filter_by_scope(self):
        first = Model.objects.create(work_type=self.scope, name='Wave')
        second = Model.objects.create(work_type=self.other_scope, name='Track')
        CatalogItem.objects.create(model=first, name='First', price_per_unit=10)
        CatalogItem.objects.create(model=second, name='Second', price_per_unit=20)
        self.assertEqual([row['id'] for row in self.client.get('/api/catalog/styles/', {'work_type': self.scope.pk}).data], [first.pk])
        self.assertEqual([row['name'] for row in self.client.get('/api/catalog/options/', {'work_type': self.scope.pk}).data], ['First'])

    def test_scope_required_and_duplicate_style_is_rejected(self):
        self.assertEqual(self.client.post('/api/catalog/styles/', {'name': 'Wave'}, format='json').status_code, 400)
        Model.objects.create(work_type=self.scope, name='Wave')
        self.assertEqual(self.client.post('/api/catalog/styles/', {'name': 'wave', 'work_type': self.scope.pk}, format='json').status_code, 400)

    def test_migration_preserves_legacy_style_and_option_ids_and_names(self):
        category = FabricType.objects.create(work_type=self.scope, name='Legacy group')
        style = Model.objects.create(fabric_type=category, name='Legacy style')
        option = CatalogItem.objects.create(model=style, name='Legacy option', price_per_unit='17.50')
        Model.objects.filter(pk=style.pk).update(work_type=None)
        migration = import_module('catalog.migrations.0003_model_work_type_alter_model_fabric_type')
        migration.link_styles_to_scopes(apps, SimpleNamespace(connection=connection))
        style.refresh_from_db()
        option.refresh_from_db()
        self.assertEqual(style.work_type_id, self.scope.pk)
        self.assertEqual(style.name, 'Legacy style')
        self.assertEqual(option.model_id, style.pk)
        self.assertEqual(str(option.price_per_unit), '17.50')
