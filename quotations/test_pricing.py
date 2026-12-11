from copy import deepcopy
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from appointments.models import Appointment
from catalog.models import WorkType, FabricType, Model, CatalogItem, MotorType, ChargeTemplate
from customers.models import Customer
from .models import Quotation, SurfaceSpec


class QuotationPricingTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(email='quotes@example.com', full_name='Quotation Assignee')
        cls.customer = Customer.objects.create(first_name='Trade', last_name='Customer', phone='+971501234567')
        cls.appointment = Appointment.objects.create(customer=cls.customer, title='Measure', appointment_date=timezone.now().date(), appointment_time='10:00', end_time='11:00', job_type='measurement', assigned_to=cls.user)
        cls.work = WorkType.objects.create(name='Curtains', pricing_unit='m2', features={'motor': True, 'charges': True, 'pelmet': True})
        fabric = FabricType.objects.create(work_type=cls.work, name='Fabric')
        model = Model.objects.create(fabric_type=fabric, name='Model')
        cls.item = CatalogItem.objects.create(model=model, name='Item', price_per_unit='120')
        cls.motor = MotorType.objects.create(name='Motor', price_per_m2='180')
        cls.work.motors.add(cls.motor)
        cls.control = ChargeTemplate.objects.create(name='Fitting', kind='motorized', unit='m', price='10')
        cls.alexa = ChargeTemplate.objects.create(name='Alexa', kind='alexa', unit='flat', price='50')
        cls.pelmet = ChargeTemplate.objects.create(name='Pelmet', kind='pelmet', unit='m', price='90')
        cls.delivery = ChargeTemplate.objects.create(name='Delivery', kind='other', unit='flat', price='25')
        cls.work.charges.add(cls.control, cls.alexa, cls.pelmet, cls.delivery)
        cls.spec_data = {
            'fabric_type': fabric.id, 'model': model.id, 'catalog_item': cls.item.id,
            'motor_control_type': 'motorized', 'motor_type': cls.motor.id,
            'motor_quantity': 2, 'motor_pricing_unit': 'unit',
            'selected_charge_ids': [cls.control.id, cls.alexa.id, cls.pelmet.id, cls.delivery.id],
            'charge_lines': [{'id': cls.delivery.id, 'quantity': 3}],
            'smart_integration': True, 'alexa_quantity': 2,
            'pelmet_enabled': True, 'pelmet_width_cm': '200',
            'price_overrides': {'fabric': '90', 'motor': '100', f'charge:{cls.alexa.id}': '40', f'charge:{cls.pelmet.id}': '70', f'charge:{cls.delivery.id}': '20'},
        }
        cls.payload = {
            'customer': cls.customer.id, 'appointment': cls.appointment.id,
            'work_type': cls.work.id, 'quote_type': 'b2b', 'discount_percentage': '10',
            'valid_until': str(timezone.now().date() + timedelta(days=30)),
            'show_price_breakdown': False,
            'areas_data': [{'area_type': 'Room', 'display_name': 'Living room', 'surfaces': [{
                'surface_name': 'Window', 'surface_type': 'window_curtain_path', 'width_cm': '200', 'height_cm': '300', 'spec': cls.spec_data,
            }]}],
        }

    def setUp(self):
        self.client.force_authenticate(self.user)

    def create_quote(self, payload=None):
        response = self.client.post(reverse('quotation-list'), deepcopy(payload or self.payload), format='json')
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def test_flat_scope_charges_once_per_surface_independent_of_dimensions(self):
        self.work.pricing_unit = 'flat'
        self.work.save(update_fields=['pricing_unit'])
        payload = deepcopy(self.payload)
        payload.update(appointment=None, quote_type='b2c', discount_percentage='0')
        surface = payload['areas_data'][0]['surfaces'][0]
        surface['spec'].update(motor_type=None, motor_control_type='manual', selected_charge_ids=[],
                               charge_lines=[], smart_integration=False, alexa_quantity=0,
                               pelmet_enabled=False, price_overrides={})
        second = deepcopy(surface)
        second.update(surface_name='Large sofa', width_cm=600, height_cm=700, sort_order=1)
        payload['areas_data'][0]['surfaces'].append(second)
        created = self.create_quote(payload)
        self.assertEqual([row['spec']['fabric_total'] for row in created['areas'][0]['surfaces']], ['120.00', '120.00'])
        self.assertEqual(created['subtotal'], '240.00')
        self.assertEqual(created['total'], '252.00')
        self.assertEqual(Decimal(created['areas'][0]['surfaces'][1]['calculated_area_m2']), Decimal('42'))
        surface.update(width_cm=400, height_cm=800)
        response = self.client.patch(reverse('quotation-detail', args=[created['id']]), payload, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        reopened = self.client.get(reverse('quotation-detail', args=[created['id']])).data
        self.assertEqual(reopened['subtotal'], '240.00')
        response = self.client.post(reverse('quotation-duplicate', args=[created['id']]), {}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['subtotal'], '240.00')

    def test_flat_scope_b2b_rates_discount_and_other_charge_units(self):
        self.work.pricing_unit = 'flat'
        self.work.save(update_fields=['pricing_unit'])
        created = self.create_quote()
        spec = created['areas'][0]['surfaces'][0]['spec']
        self.assertEqual(spec['fabric_total'], '90.00')
        self.assertEqual(spec['motor_charge_total'], '200.00')
        self.assertEqual(spec['alexa_total'], '80.00')
        self.assertEqual(spec['pelmet_total'], '140.00')
        self.assertEqual(spec['addon_amount'], '60.00')
        self.assertEqual(created['subtotal'], '590.00')
        self.assertEqual(created['discount_amount'], '59.00')
        self.assertEqual(created['total'], '557.55')

    def test_flat_scope_keeps_area_based_motors_and_charges(self):
        self.work.pricing_unit = 'flat'
        self.work.save(update_fields=['pricing_unit'])
        area_charge = ChargeTemplate.objects.create(name='Area fitting', kind='other', unit='m2', price='5')
        self.work.charges.add(area_charge)
        payload = deepcopy(self.payload)
        payload['areas_data'][0]['surfaces'][0]['spec'].update(
            motor_pricing_unit='m2', motor_quantity=1, selected_charge_ids=[area_charge.pk],
            charge_lines=[{'id': area_charge.pk, 'quantity': 2}], smart_integration=False,
            alexa_quantity=0, pelmet_enabled=False, price_overrides={},
        )
        created = self.create_quote(payload)
        spec = created['areas'][0]['surfaces'][0]['spec']
        self.assertEqual(spec['fabric_total'], '120.00')
        self.assertEqual(spec['motor_charge_total'], '1080.00')
        self.assertEqual(spec['addon_amount'], '60.00')
        self.assertEqual(created['subtotal'], '1260.00')

    def test_b2b_rates_quantities_discount_and_assignee_survive_reopening(self):
        data = self.create_quote()
        reopened = self.client.get(reverse('quotation-detail', args=[data['id']])).data
        self.assertEqual(reopened['subtotal'], '1040.00')
        self.assertEqual(reopened['discount_amount'], '104.00')
        self.assertEqual(reopened['vat'], '46.80')
        self.assertEqual(reopened['total'], '982.80')
        self.assertEqual(reopened['assigned_to'], self.user.id)
        self.assertEqual(reopened['assigned_to_name'], 'Quotation Assignee')
        self.assertFalse(reopened['show_price_breakdown'])
        area = reopened['areas'][0]
        self.assertEqual(area['subtotal'], '1040.00')
        self.assertEqual(Decimal(area['total_area_m2']), Decimal('6'))
        spec = area['surfaces'][0]['spec']
        self.assertEqual(spec['motor_quantity'], 2)
        self.assertEqual(spec['motor_charge_total'], '200.00')
        self.assertEqual(spec['pelmet_total'], '140.00')
        self.assertEqual(spec['addon_amount'], '60.00')
        delivery = next(line for line in spec['charge_lines'] if line['id'] == self.delivery.id)
        self.assertEqual(delivery['quantity'], 3)
        self.assertEqual(delivery['price'], '20.00')
        self.item.refresh_from_db()
        self.motor.refresh_from_db()
        self.delivery.refresh_from_db()
        self.assertEqual(self.item.price_per_unit, Decimal('120'))
        self.assertEqual(self.motor.price_per_m2, Decimal('180'))
        self.assertEqual(self.delivery.price, Decimal('25'))

    def test_b2c_rejects_custom_rates(self):
        payload = deepcopy(self.payload)
        payload['quote_type'] = 'b2c'
        response = self.client.post(reverse('quotation-list'), payload, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Quotation.objects.count(), 0)

    def test_b2c_keeps_catalog_rates_and_multiplies_quantities(self):
        payload = deepcopy(self.payload)
        payload['quote_type'] = 'b2c'
        payload['areas_data'][0]['surfaces'][0]['spec']['price_overrides'] = {}
        data = self.create_quote(payload)
        self.assertEqual(data['subtotal'], '1455.00')

    def test_switch_to_b2c_resets_overrides_without_resubmitting_areas(self):
        data = self.create_quote()
        response = self.client.patch(reverse('quotation-detail', args=[data['id']]), {'quote_type': 'b2c'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['subtotal'], '1455.00')
        self.assertEqual(response.data['areas'][0]['surfaces'][0]['spec']['price_overrides'], {})

    def test_running_metres_use_true_area_for_motor_and_m2_charges(self):
        self.work.pricing_unit = 'm'
        self.work.save()
        charge = ChargeTemplate.objects.create(name='Area fitting', kind='other', unit='m2', price='5')
        self.work.charges.add(charge)
        payload = deepcopy(self.payload)
        spec = payload['areas_data'][0]['surfaces'][0]['spec']
        spec.update(motor_pricing_unit='m2', motor_quantity=1, price_overrides={}, selected_charge_ids=[charge.id], charge_lines=[{'id': charge.id, 'quantity': 2}], smart_integration=False, pelmet_enabled=False)
        data = self.create_quote(payload)
        surface = data['areas'][0]['surfaces'][0]
        self.assertEqual(Decimal(surface['calculated_area_m2']), Decimal('6'))
        self.assertEqual(surface['spec']['fabric_total'], '240.00')
        self.assertEqual(surface['spec']['motor_charge_total'], '1080.00')
        self.assertEqual(surface['spec']['addon_amount'], '60.00')
        self.assertEqual(data['subtotal'], '1380.00')

    def test_duplicate_preserves_pricing_and_display_settings(self):
        data = self.create_quote()
        response = self.client.post(reverse('quotation-duplicate', args=[data['id']]), {}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['total'], data['total'])
        self.assertFalse(response.data['show_price_breakdown'])
        spec = response.data['areas'][0]['surfaces'][0]['spec']
        self.assertEqual(spec['price_overrides']['motor'], '100.00')
        self.assertEqual(spec['motor_quantity'], 2)
        self.assertEqual(spec['addon_amount'], '60.00')

    def test_editing_and_removing_addons_does_not_leave_old_amounts(self):
        data = self.create_quote()
        payload = deepcopy(self.payload)
        spec = payload['areas_data'][0]['surfaces'][0]['spec']
        spec['selected_charge_ids'].remove(self.delivery.id)
        spec['charge_lines'] = []
        response = self.client.patch(reverse('quotation-detail', args=[data['id']]), payload, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        saved = response.data['areas'][0]['surfaces'][0]['spec']
        self.assertEqual(saved['addon_amount'], '0.00')
        self.assertEqual(saved['addon_label'], '')

    def test_invalid_quantities_rates_and_discount_are_rejected(self):
        for changes in ({'motor_quantity': 0}, {'motor_quantity': 1.5}, {'motor_quantity': 10000}, {'price_overrides': {'fabric': '-1'}}, {'price_overrides': {'fabric': 'NaN'}}, {'charge_lines': [{'id': self.delivery.id, 'quantity': 0}]}, {'pelmet_width_cm': '-5'}):
            with self.subTest(changes=changes):
                payload = deepcopy(self.payload)
                payload['areas_data'][0]['surfaces'][0]['spec'].update(changes)
                response = self.client.post(reverse('quotation-list'), payload, format='json')
                self.assertEqual(response.status_code, 400, response.data)
        for discount in ('-1', '100.01'):
            payload = deepcopy(self.payload)
            payload['discount_percentage'] = discount
            self.assertEqual(self.client.post(reverse('quotation-list'), payload, format='json').status_code, 400)

    def test_discount_boundaries_and_multiple_surfaces(self):
        for discount, total in [('0', '2184.00'), ('100', '0.00')]:
            with self.subTest(discount=discount):
                payload = deepcopy(self.payload)
                payload['appointment'] = None
                payload['discount_percentage'] = discount
                payload['areas_data'][0]['surfaces'].append(deepcopy(payload['areas_data'][0]['surfaces'][0]))
                data = self.create_quote(payload)
                self.assertEqual(data['subtotal'], '2080.00')
                self.assertEqual(data['total'], total)

    def test_rates_and_charge_totals_round_before_quotation_totals(self):
        payload = deepcopy(self.payload)
        spec = payload['areas_data'][0]['surfaces'][0]['spec']
        spec.update(motor_control_type='manual', motor_type=None, selected_charge_ids=[], charge_lines=[], smart_integration=False, pelmet_enabled=False, price_overrides={'fabric': '1.01'})
        surface = payload['areas_data'][0]['surfaces'][0]
        surface.update(width_cm='100', height_cm='50')
        data = self.create_quote(payload)
        self.assertEqual(data['subtotal'], '0.51')
        self.assertEqual(data['discount_amount'], '0.05')
        self.assertEqual(data['vat'], '0.02')
        self.assertEqual(data['total'], '0.48')

    def test_charge_snapshots_do_not_change_when_catalog_is_updated(self):
        data = self.create_quote()
        self.delivery.price = '99'
        self.delivery.save()
        response = self.client.get(reverse('quotation-detail', args=[data['id']]))
        spec = response.data['areas'][0]['surfaces'][0]['spec']
        self.assertEqual(spec['addon_amount'], '60.00')
        self.assertEqual(next(line['price'] for line in spec['charge_lines'] if line['id'] == self.delivery.id), '20.00')

    def test_charge_from_another_work_type_cannot_be_used_via_quantity_lines(self):
        outsider = ChargeTemplate.objects.create(name='Unavailable charge', kind='other', price='1')
        payload = deepcopy(self.payload)
        spec = payload['areas_data'][0]['surfaces'][0]['spec']
        spec.pop('selected_charge_ids')
        spec['charge_lines'] = [{'id': outsider.id, 'quantity': 1}]
        response = self.client.post(reverse('quotation-list'), payload, format='json')
        self.assertEqual(response.status_code, 400)

    def test_unassigned_quotation_response_is_explicit(self):
        payload = deepcopy(self.payload)
        payload['appointment'] = None
        data = self.create_quote(payload)
        self.assertIsNone(data['assigned_to'])
        self.assertIsNone(data['assigned_to_name'])
