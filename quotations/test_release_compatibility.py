from copy import deepcopy
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from catalog.models import CatalogItem, Model, MotorType, WorkType
from customers.models import Customer
from .models import Quotation


class MergedReleaseCompatibilityTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(email='release-compatibility@example.test')
        cls.customer = Customer.objects.create(first_name='Customer', created_by=cls.user)
        cls.scope = WorkType.objects.create(name='Curtains', features={'motor': True})
        style = Model.objects.create(work_type=cls.scope, name='Wave')
        cls.option = CatalogItem.objects.create(model=style, name='Sheer', price_per_unit=25)
        cls.motor = MotorType.objects.create(name='Motor', price_per_m2=35)
        cls.scope.motors.add(cls.motor)
        cls.payload = {
            'customer': cls.customer.pk, 'appointment': None, 'work_type': cls.scope.pk,
            'valid_until': str(date.today() + timedelta(days=30)),
            'areas_data': [{'area_type': 'Room', 'display_name': 'Room', 'surfaces': [{
                'surface_name': 'Window', 'surface_type': 'Window', 'width_cm': 200, 'height_cm': 300,
                'work_type': cls.scope.pk, 'spec': {'model': style.pk, 'catalog_item': cls.option.pk},
            }]}],
        }

    def setUp(self):
        self.client.force_authenticate(self.user)

    def create_quote(self, payload=None):
        response = self.client.post('/api/quotations/', payload or self.payload, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def test_custom_surface_type_survives_edit_reopen_and_duplicate(self):
        payload = deepcopy(self.payload)
        label = 'Balcony / نافذة – East side'
        payload['areas_data'][0]['surfaces'][0]['surface_type'] = label
        created = self.create_quote(payload)
        self.assertEqual(created['areas'][0]['surfaces'][0]['surface_type'], label)
        edited_label = 'Tall terrace opening with curved ceiling and a separate side panel'
        payload['areas_data'][0]['surfaces'][0]['surface_type'] = edited_label
        response = self.client.patch(f"/api/quotations/{created['id']}/", payload, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        reopened = self.client.get(f"/api/quotations/{created['id']}/").data
        self.assertEqual(reopened['areas'][0]['surfaces'][0]['surface_type'], edited_label)
        response = self.client.post(f"/api/quotations/{created['id']}/duplicate/", {}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['areas'][0]['surfaces'][0]['surface_type'], edited_label)

    def test_window_default_and_all_legacy_surface_types_are_preserved(self):
        types = ['Window', 'window_curtain_path', 'wall_to_wall_track', 'bay_window', 'sliding_door']
        payload = deepcopy(self.payload)
        template = payload['areas_data'][0]['surfaces'][0]
        payload['areas_data'][0]['surfaces'] = [
            {**deepcopy(template), 'surface_name': f'Surface {index}', 'surface_type': value, 'sort_order': index}
            for index, value in enumerate(types)
        ]
        created = self.create_quote(payload)
        self.assertEqual([surface['surface_type'] for surface in created['areas'][0]['surfaces']], types)

    def test_empty_or_overlong_surface_type_is_rejected_without_partial_save(self):
        for value in ('', '   ', 'x' * 101):
            with self.subTest(surface_type=value):
                payload = deepcopy(self.payload)
                payload['areas_data'][0]['surfaces'][0]['surface_type'] = value
                response = self.client.post('/api/quotations/', payload, format='json')
                self.assertEqual(response.status_code, 400, response.data)
                self.assertEqual(Quotation.objects.count(), 0)

    def motor_payload(self, basis=None):
        payload = deepcopy(self.payload)
        spec = payload['areas_data'][0]['surfaces'][0]['spec']
        spec.update(motor_type=self.motor.pk, motor_control_type='motorized', motor_quantity=2)
        if basis:
            spec['motor_pricing_unit'] = basis
        return payload

    def test_flat_motor_default_prices_by_quantity_and_keeps_saved_basis(self):
        response = self.client.patch(f'/api/catalog/motors/{self.motor.pk}/', {'pricing_unit': 'flat'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        created = self.create_quote(self.motor_payload())
        spec = created['areas'][0]['surfaces'][0]['spec']
        self.assertEqual(spec['motor_pricing_unit'], 'unit')
        self.assertEqual(spec['motor_charge_total'], '70.00')
        self.assertEqual(created['subtotal'], '220.00')
        self.client.patch(f'/api/catalog/motors/{self.motor.pk}/', {'pricing_unit': 'm2'}, format='json')
        response = self.client.post(f"/api/quotations/{created['id']}/duplicate/", {}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['areas'][0]['surfaces'][0]['spec']['motor_pricing_unit'], 'unit')
        self.assertEqual(response.data['subtotal'], '220.00')

    def test_area_motor_default_and_explicit_quote_basis_remain_supported(self):
        created = self.create_quote(self.motor_payload())
        self.assertEqual(created['areas'][0]['surfaces'][0]['spec']['motor_charge_total'], '420.00')
        self.client.patch(f'/api/catalog/motors/{self.motor.pk}/', {'pricing_unit': 'flat'}, format='json')
        created = self.create_quote(self.motor_payload('m2'))
        self.assertEqual(created['areas'][0]['surfaces'][0]['spec']['motor_charge_total'], '420.00')
        created = self.create_quote(self.motor_payload('unit'))
        self.assertEqual(created['areas'][0]['surfaces'][0]['spec']['motor_charge_total'], '70.00')
