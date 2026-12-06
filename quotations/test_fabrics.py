from copy import deepcopy
from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.db import connection
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework.test import APITestCase

from catalog.models import WorkType, Model, CatalogItem
from customers.models import Customer
from users.models import Role
from .models import FabricPhoto, Quotation


class SurfaceFabricWorkflowTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        role = Role.objects.create(name='Salesman')
        cls.user = get_user_model().objects.create_user(email='fabric-owner@example.test', role=role)
        cls.other = get_user_model().objects.create_user(email='fabric-other@example.test', role=role)
        cls.scope = WorkType.objects.create(name='Fabric scope')
        cls.style = Model.objects.create(work_type=cls.scope, name='Wave')
        cls.option = CatalogItem.objects.create(model=cls.style, name='Option', price_per_unit=25)
        cls.customer = Customer.objects.create(first_name='Fabric customer', created_by=cls.user)

    def setUp(self):
        self.client.force_authenticate(self.user)
        Path(settings.BASE_DIR / '.tools').mkdir(exist_ok=True)
        self.storage_dir = TemporaryDirectory(dir=settings.BASE_DIR / '.tools')
        field = FabricPhoto._meta.get_field('image')
        original = field.storage
        field.storage = FileSystemStorage(location=self.storage_dir.name)
        self.addCleanup(setattr, field, 'storage', original)
        self.addCleanup(self.storage_dir.cleanup)

    def image(self):
        output = BytesIO()
        Image.new('RGB', (4, 4), 'blue').save(output, format='PNG')
        return SimpleUploadedFile('fabric.png', output.getvalue(), content_type='image/png')

    def upload(self):
        response = self.client.post('/api/quotations/fabric-photos/', {'image': self.image()}, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        return response.json()

    def payload(self, fabrics, surfaces=1):
        surface = {'surface_name': 'Window 1', 'surface_type': 'bay_window', 'work_type': self.scope.pk,
                   'width_cm': 200, 'height_cm': 300, 'spec': {'model': self.style.pk, 'catalog_item': self.option.pk,
                   'fabric_type': None, 'fabrics': fabrics}}
        rows = [{**deepcopy(surface), 'surface_name': f'Window {index + 1}'} for index in range(surfaces)]
        return {'customer': self.customer.pk, 'appointment': None, 'work_type': self.scope.pk,
                'valid_until': '2027-02-01', 'areas_data': [{'area_type': 'Room', 'display_name': 'Room', 'surfaces': rows}]}

    def test_three_fabrics_per_surface_save_edit_and_duplicate_with_private_photos(self):
        photo = self.upload()
        fabrics = [{'code': f'FB-{index}', 'name': f'Fabric {index}', 'photo': photo['id'] if index == 1 else None} for index in range(1, 4)]
        response = self.client.post('/api/quotations/', self.payload(fabrics, surfaces=2), format='json')
        self.assertEqual(response.status_code, 201, response.data)
        quote_id = response.data['id']
        self.assertEqual(len(response.data['areas'][0]['surfaces'][0]['spec']['fabrics']), 3)
        self.assertEqual(len(response.data['areas'][0]['surfaces'][1]['spec']['fabrics']), 3)
        self.assertEqual(response.data['subtotal'], '300.00')
        response = self.client.patch(f'/api/quotations/{quote_id}/', self.payload(fabrics[:2]), format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(response.data['areas'][0]['surfaces'][0]['spec']['fabrics']), 2)
        duplicate = self.client.post(f'/api/quotations/{quote_id}/duplicate/', {}, format='json')
        self.assertEqual(duplicate.status_code, 201, duplicate.data)
        self.assertEqual(duplicate.json()['areas'][0]['surfaces'][0]['spec']['fabrics'][0]['photo'], photo['id'])
        image = self.client.get(photo['url'])
        self.assertEqual(image.status_code, 200)
        self.assertEqual(image['Content-Type'], 'image/png')
        b''.join(image.streaming_content)
        self.assertEqual(self.client.delete(photo['url']).status_code, 409)

    def test_fourth_fabric_is_rejected_without_partial_write(self):
        rows = [{'code': str(index), 'name': 'Fabric'} for index in range(4)]
        response = self.client.post('/api/quotations/', self.payload(rows), format='json')
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(Quotation.objects.count(), 0)
        response = self.client.post('/api/quotations/', self.payload(rows[:3]), format='json')
        quote_id = response.data['id']
        response = self.client.patch(f'/api/quotations/{quote_id}/', self.payload(rows), format='json')
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(Quotation.objects.get(pk=quote_id).areas.first().surfaces.first().spec.fabrics.count(), 3)

    def test_photo_upload_rejects_non_images_and_unauthenticated_access(self):
        response = self.client.post('/api/quotations/fabric-photos/', {'image': SimpleUploadedFile('fake.png', b'not an image')}, format='multipart')
        self.assertEqual(response.status_code, 400)
        self.client.force_authenticate(None)
        response = self.client.post('/api/quotations/fabric-photos/', {'image': self.image()}, format='multipart')
        self.assertEqual(response.status_code, 401)

    def test_another_salesman_cannot_view_or_attach_private_photo(self):
        photo = self.upload()
        created = self.client.post('/api/quotations/', self.payload([{'code': 'Private', 'photo': photo['id']}]), format='json')
        self.assertEqual(created.status_code, 201, created.data)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(photo['url']).status_code, 404)
        self.assertEqual(self.client.delete(photo['url']).status_code, 404)
        other_customer = Customer.objects.create(first_name='Other', created_by=self.other)
        data = self.payload([{'code': 'Other', 'name': 'Other', 'photo': photo['id']}])
        data['customer'] = other_customer.pk
        self.assertEqual(self.client.post('/api/quotations/', data, format='json').status_code, 400)

    def test_legacy_edit_keeps_all_fabric_descriptions(self):
        fabrics = [{'code': 'A', 'name': 'Sheer'}, {'code': 'B', 'name': 'Lining'}, {'code': 'C', 'name': 'Blackout'}]
        response = self.client.post('/api/quotations/', self.payload(fabrics), format='json')
        quote_id = response.data['id']
        legacy = self.payload([])
        del legacy['areas_data'][0]['surfaces'][0]['spec']['fabrics']
        legacy['areas_data'][0]['surfaces'][0]['spec']['fabric_code'] = 'Updated A'
        response = self.client.patch(f'/api/quotations/{quote_id}/', legacy, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        saved = response.data['areas'][0]['surfaces'][0]['spec']['fabrics']
        self.assertEqual([row['name'] for row in saved], ['Sheer', 'Lining', 'Blackout'])
        self.assertEqual(saved[0]['code'], 'Updated A')

    def test_migration_preserves_legacy_fabric_codes_and_totals(self):
        data = self.payload([])
        spec_data = data['areas_data'][0]['surfaces'][0]['spec']
        del spec_data['fabrics']
        spec_data['fabric_code'] = 'LEGACY-001'
        response = self.client.post('/api/quotations/', data, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        quotation = Quotation.objects.get(pk=response.data['id'])
        spec = quotation.areas.first().surfaces.first().spec
        spec.fabrics.all().delete()
        total = quotation.total
        migration = import_module('quotations.migrations.0007_fabricphoto_surfacefabric')
        migration.preserve_existing_fabric_codes(apps, SimpleNamespace(connection=connection))
        migration.preserve_existing_fabric_codes(apps, SimpleNamespace(connection=connection))
        quotation.refresh_from_db()
        self.assertEqual(spec.fabrics.count(), 1)
        self.assertEqual(spec.fabrics.get().code, 'LEGACY-001')
        self.assertEqual(quotation.total, total)
