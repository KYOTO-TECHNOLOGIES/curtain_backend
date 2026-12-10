from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from .models import WorkType


class MotorPricingUnitTests(APITestCase):
    def setUp(self):
        self.client.force_authenticate(get_user_model().objects.create_user(email='motor-units@example.test'))

    def test_flat_motor_unit_is_saved_updated_and_included_in_scope_responses(self):
        response = self.client.post('/api/catalog/motors/', {
            'name': 'Flat motor', 'price_per_m2': '35.00', 'pricing_unit': 'flat',
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data.get('pricing_unit'), 'flat')
        motor_id = response.data['id']
        scope = WorkType.objects.create(name='Curtains', features={'motor': True})
        scope.motors.add(motor_id)
        response = self.client.get('/api/catalog/work-types/')
        self.assertEqual(response.data[0]['motors'][0]['pricing_unit'], 'flat')
        response = self.client.get('/api/catalog/motors/', {'work_type': scope.pk})
        self.assertEqual(response.data[0]['pricing_unit'], 'flat')
        response = self.client.patch(f'/api/catalog/motors/{motor_id}/', {'pricing_unit': 'm2'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.client.get(f'/api/catalog/motors/{motor_id}/').data['pricing_unit'], 'm2')
        self.assertEqual(response.data['price_per_m2'], '35.00')

    def test_motor_unit_defaults_to_area_and_unknown_unit_is_rejected(self):
        response = self.client.post('/api/catalog/motors/', {'name': 'Area motor', 'price_per_m2': '20'}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data.get('pricing_unit'), 'm2')
        response = self.client.patch(f"/api/catalog/motors/{response.data['id']}/", {'pricing_unit': 'metre'}, format='json')
        self.assertEqual(response.status_code, 400, response.data)
