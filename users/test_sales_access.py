from datetime import date
from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase
from appointments.models import Appointment
from catalog.models import WorkType
from customers.models import Customer
from quotations.models import Quotation
from orders.models import Order, Invoice
from .models import Role


class SalesContactAccessTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        role = Role.objects.create(name='Salesman')
        User = get_user_model()
        cls.admin = User.objects.create_user(email='admin-access@example.test', is_superuser=True)
        cls.sales = User.objects.create_user(email='sales-access@example.test', role=role)
        cls.other_sales = User.objects.create_user(email='other-access@example.test', role=role)
        cls.customer = Customer.objects.create(first_name='Own', phone='971501111111', created_by=cls.admin)
        cls.other = Customer.objects.create(first_name='Private', phone='971509999999', email='private@example.test', created_by=cls.admin)
        scope = WorkType.objects.create(name='Privacy Scope')
        cls.scope = scope
        cls.appointments = []
        cls.quotes = []
        cls.orders = []
        cls.invoices = []
        for customer, salesman in [(cls.customer, cls.sales), (cls.other, cls.other_sales)]:
            appointment = Appointment.objects.create(customer=customer, assigned_to=salesman, title='Visit',
                appointment_date=date(2027, 1, 1), appointment_time='09:00', job_type='measurement', status='scheduled')
            quote = Quotation.objects.create(customer=customer, appointment=appointment, work_type=scope,
                valid_until=date(2027, 2, 1), status='accepted', prepared_by=salesman)
            order = Order.objects.create(customer=customer, quotation=quote)
            invoice = Invoice.objects.create(customer=customer, order=order, total_amount=100, due_date=date(2027, 2, 1))
            cls.appointments.append(appointment)
            cls.quotes.append(quote)
            cls.orders.append(order)
            cls.invoices.append(invoice)

    def setUp(self):
        self.client.force_authenticate(self.sales)

    def test_lists_search_and_direct_ids_do_not_reveal_other_contact(self):
        for endpoint in ('customers', 'appointments', 'quotations', 'orders', 'invoices'):
            response = self.client.get(f'/api/{endpoint}/')
            self.assertEqual(response.status_code, 200, response.data)
            self.assertNotIn(self.other.phone, response.content.decode())
            self.assertIn(self.customer.phone, response.content.decode())
            response = self.client.get(f'/api/{endpoint}/', {'search': self.other.phone})
            self.assertEqual(response.data['count'], 0, endpoint)
        for endpoint, pk in [('customers', self.other.pk), ('appointments', self.appointments[1].pk),
                             ('quotations', self.quotes[1].pk), ('orders', self.orders[1].pk), ('invoices', self.invoices[1].pk)]:
            self.assertEqual(self.client.get(f'/api/{endpoint}/{pk}/').status_code, 404, endpoint)

    def test_lookup_and_create_or_get_cannot_bypass_scope(self):
        response = self.client.get('/api/customers/lookup/', {'email': self.other.email})
        self.assertEqual(response.status_code, 403)
        self.assertNotIn(self.other.phone, response.content.decode())
        response = self.client.post('/api/customers/create-or-get/', {'email': self.other.email}, format='json')
        self.assertEqual(response.status_code, 403)
        self.assertNotIn(self.other.phone, response.content.decode())

    def test_customer_creator_does_not_retain_access_after_assignment_to_other_salesman(self):
        Customer.objects.filter(pk=self.other.pk).update(created_by=self.sales)
        self.assertEqual(self.client.get(f'/api/customers/{self.other.pk}/').status_code, 404)

    def test_self_assignment_cannot_claim_another_customer(self):
        response = self.client.post('/api/appointments/', {
            'customer_id': self.other.pk, 'assigned_to': self.sales.pk, 'title': 'Claim',
            'appointment_date': '2027-01-02', 'appointment_time': '10:00', 'job_type': 'measurement',
        }, format='json')
        self.assertEqual(response.status_code, 403, response.data)
        response = self.client.post('/api/appointments/', {
            'customer_phone': self.other.phone, 'assigned_to': self.sales.pk, 'title': 'Claim',
            'appointment_date': '2027-01-02', 'appointment_time': '10:00', 'job_type': 'measurement',
        }, format='json')
        self.assertEqual(response.status_code, 403, response.data)

    def test_salesman_cannot_reassign_booking(self):
        response = self.client.patch(f'/api/appointments/{self.appointments[0].pk}/assign/', {'assigned_to': self.other_sales.pk}, format='json')
        self.assertEqual(response.status_code, 403, response.data)
        response = self.client.patch(f'/api/appointments/{self.appointments[0].pk}/', {'assigned_to': self.other_sales.pk}, format='json')
        self.assertEqual(response.status_code, 400, response.data)

    def test_customer_only_quotation_is_owned_by_its_salesman(self):
        response = self.client.post('/api/quotations/', {
            'customer': self.customer.pk, 'appointment': None, 'work_type': self.scope.pk, 'valid_until': '2027-02-01',
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.client.force_authenticate(self.other_sales)
        self.assertEqual(self.client.get(f"/api/quotations/{response.data['id']}/").status_code, 404)

    def test_writes_cannot_link_to_private_sales_records(self):
        response = self.client.post('/api/quotations/', {
            'customer': self.other.pk, 'appointment': self.appointments[1].pk,
            'work_type': self.scope.pk, 'valid_until': '2027-02-01',
        }, format='json')
        self.assertEqual(response.status_code, 403, response.data)
        response = self.client.post('/api/payments/', {
            'invoice': self.invoices[1].pk, 'amount': 10, 'method': 'cash', 'payment_date': '2027-01-02',
        }, format='json')
        self.assertEqual(response.status_code, 403, response.data)

    def test_admin_can_access_both(self):
        self.client.force_authenticate(self.admin)
        response = self.client.get('/api/customers/')
        self.assertIn(self.other.phone, response.content.decode())
        self.assertIn(self.customer.phone, response.content.decode())

    def test_salesman_cannot_change_own_role_to_bypass_contact_access(self):
        for role in (None, Role.objects.create(name='Admin').pk):
            response = self.client.patch(f'/api/users/{self.sales.pk}/', {'role_id': role}, format='json')
            self.assertEqual(response.status_code, 403)
        self.sales.refresh_from_db()
        self.assertEqual(self.sales.role.name, 'Salesman')

    def test_staff_salesman_cannot_change_roles_or_create_an_admin_account(self):
        self.sales.is_staff = True
        self.sales.save()
        admin_role = Role.objects.create(name='Admin')
        self.assertEqual(self.client.patch(f'/api/roles/{self.sales.role_id}/', {'name': 'Admin'}, format='json').status_code, 403)
        self.assertEqual(self.client.post('/api/users/', {
            'email': 'bypass@example.test', 'password': 'NotAnActualPassword1', 'role_id': admin_role.pk,
        }, format='json').status_code, 403)

    def test_activity_details_cannot_reveal_private_customer(self):
        from activities.models import ActivityLog
        from django.contrib.contenttypes.models import ContentType
        ActivityLog.objects.create(content_type=ContentType.objects.get_for_model(Customer),
                                   object_id=self.other.pk, action='Updated customer',
                                   details={'phone': self.other.phone}, user=self.other_sales)
        response = self.client.get('/api/activities/activity-logs/')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(self.other.phone, response.content.decode())
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get('/api/activities/activity-logs/').status_code, 401)

    def test_health_endpoint_is_available_without_contact_information(self):
        self.client.force_authenticate(None)
        response = self.client.get('/api/health/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status'], 'ok')
