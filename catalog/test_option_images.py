from io import BytesIO
from tempfile import TemporaryDirectory

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework.test import APITestCase

from .models import CatalogItem, Model, WorkType


class OptionImageTests(APITestCase):
    def setUp(self):
        self.client.force_authenticate(get_user_model().objects.create_user(email='option-image@example.test'))
        scope = WorkType.objects.create(name='Curtains', features={'images': True})
        self.style = Model.objects.create(work_type=scope, name='Wave')
        temporary_root = settings.BASE_DIR / '.tools'
        temporary_root.mkdir(exist_ok=True)
        directory = TemporaryDirectory(dir=temporary_root)
        field = CatalogItem._meta.get_field('image')
        original = field.storage
        field.storage = FileSystemStorage(location=directory.name)
        self.addCleanup(setattr, field, 'storage', original)
        self.addCleanup(directory.cleanup)

    def test_multipart_option_image_can_be_saved_reopened_and_removed(self):
        output = BytesIO()
        Image.new('RGB', (4, 4), 'blue').save(output, format='PNG')
        photo = SimpleUploadedFile('option.png', output.getvalue(), content_type='image/png')
        response = self.client.post('/api/catalog/options/', {
            'model': self.style.pk, 'name': 'Sheer', 'price_per_unit': '25.00', 'image': photo,
        }, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        option_id = response.data['id']
        image_url = response.data['image']
        self.assertTrue(image_url.endswith('.png'))
        saved = CatalogItem.objects.get(pk=option_id)
        self.assertTrue(saved.image.storage.exists(saved.image.name))
        self.assertEqual(self.client.get(f'/api/catalog/options/{option_id}/').data['image'], image_url)
        response = self.client.patch(f'/api/catalog/options/{option_id}/', {'image': None}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIsNone(response.data['image'])
        self.assertEqual(response.data['model'], self.style.pk)
        self.assertEqual(response.data['price_per_unit'], '25.00')
