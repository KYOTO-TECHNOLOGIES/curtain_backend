from datetime import date
from decimal import Decimal
from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase
from catalog.models import WorkType, FabricType, Model, CatalogItem, MotorType
from customers.models import Customer
from appointments.models import Appointment
from .models import Quotation


class SurfaceScopeTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(email='scope@example.test')
        cls.customer = Customer.objects.create(first_name='Customer', created_by=cls.user)
        cls.scopes = [WorkType.objects.create(name='Curtains', pricing_unit='m2'),
                      WorkType.objects.create(name='Tracks', pricing_unit='m')]
        cls.products = []
        for scope, price in zip(cls.scopes, (25, 40)):
            fabric = FabricType.objects.create(work_type=scope, name=scope.name)
            model = Model.objects.create(fabric_type=fabric, name=scope.name)
            item = CatalogItem.objects.create(model=model, name=scope.name, price_per_unit=price)
            cls.products.append((fabric, model, item))

    def setUp(self):
        self.client.force_authenticate(self.user)

    def surface(self, index):
        fabric, model, item = self.products[index]
        return {'surface_name': f'Surface {index}', 'surface_type': 'bay_window',
                'work_type': self.scopes[index].pk, 'width_cm': 200, 'height_cm': 300,
                'spec': {'fabric_type': fabric.pk, 'model': model.pk, 'catalog_item': item.pk}}

    def payload(self, surfaces):
        return {'customer': self.customer.pk, 'appointment': None, 'work_type': self.scopes[0].pk,
                'valid_until': '2027-02-01', 'areas_data': [{'area_type': 'living', 'display_name': 'Living', 'surfaces': surfaces}]}

    def test_mixed_scopes_price_save_and_edit_independently(self):
        response = self.client.post('/api/quotations/', self.payload([self.surface(0), self.surface(1)]), format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(Decimal(response.data['subtotal']), Decimal('230'))
        saved = response.data['areas'][0]['surfaces']
        self.assertEqual([s['work_type'] for s in saved], [scope.pk for scope in self.scopes])
        response = self.client.patch(f"/api/quotations/{response.data['id']}/", {'discount_percentage': 10}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(Decimal(response.data['total']), Decimal('217.35'))

    def test_cross_scope_product_is_rejected(self):
        surface = self.surface(1)
        surface['work_type'] = self.scopes[0].pk
        response = self.client.post('/api/quotations/', self.payload([surface]), format='json')
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(Quotation.objects.count(), 0)

    def test_legacy_edit_does_not_erase_existing_surface_scopes(self):
        payload = self.payload([self.surface(0), self.surface(1)])
        response = self.client.post('/api/quotations/', payload, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        for surface in payload['areas_data'][0]['surfaces']:
            del surface['work_type']
        response = self.client.patch(f"/api/quotations/{response.data['id']}/", payload, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual([surface['work_type'] for surface in response.data['areas'][0]['surfaces']], [scope.pk for scope in self.scopes])
        self.assertEqual(Decimal(response.data['subtotal']), Decimal('230'))

    def test_duplicate_preserves_each_scope_and_revalidates_options(self):
        response = self.client.post('/api/quotations/', self.payload([self.surface(0), self.surface(1)]), format='json')
        url = f"/api/quotations/{response.data['id']}/duplicate/"
        duplicate = self.client.post(url, {}, format='json')
        self.assertEqual(duplicate.status_code, 201, duplicate.data)
        self.assertIsNone(duplicate.data['appointment'])
        self.assertEqual([surface['work_type'] for surface in duplicate.data['areas'][0]['surfaces']], [scope.pk for scope in self.scopes])
        self.assertEqual(Decimal(duplicate.data['subtotal']), Decimal('230'))

    def test_empty_included_motor_list_does_not_allow_global_motor(self):
        scope = self.scopes[0]
        scope.features = {'motor': True}
        scope.save()
        motor = MotorType.objects.create(name='Unselected', price_per_m2=10)
        surface = self.surface(0)
        surface['spec'].update(motor_type=motor.pk, motor_control_type='motorized')
        response = self.client.post('/api/quotations/', self.payload([surface]), format='json')
        self.assertEqual(response.status_code, 400, response.data)

    def test_legacy_surface_without_scope_uses_quotation_scope(self):
        surface = self.surface(0)
        del surface['work_type']
        response = self.client.post('/api/quotations/', self.payload([surface]), format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['areas'][0]['surfaces'][0]['work_type'], self.scopes[0].pk)

    def test_customer_appointment_mismatch_cancelled_and_duplicate_are_rejected(self):
        other = Customer.objects.create(first_name='Other')
        appointment = Appointment.objects.create(customer=other, title='Measure', appointment_date=date(2027, 1, 1),
                                                 appointment_time='09:00', job_type='measurement', status='scheduled')
        payload = self.payload([self.surface(0)])
        payload['appointment'] = appointment.pk
        self.assertEqual(self.client.post('/api/quotations/', payload, format='json').status_code, 400)
        payload['customer'] = other.pk
        self.assertEqual(self.client.post('/api/quotations/', payload, format='json').status_code, 201)
        self.assertEqual(self.client.post('/api/quotations/', payload, format='json').status_code, 400)
        Quotation.objects.all().delete()
        appointment.status = 'cancelled'
        appointment.save()
        self.assertEqual(self.client.post('/api/quotations/', payload, format='json').status_code, 400)
