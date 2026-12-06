from datetime import date, timedelta
from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase
from customers.models import Customer
from .models import Appointment


class AppointmentWorkflowTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(email='workflow@example.test', full_name='Scheduler')
        cls.customer = Customer.objects.create(first_name='Customer', phone='971500001111', created_by=cls.user)
        cls.appointment = Appointment.objects.create(
            customer=cls.customer, title='Measure', appointment_date=date(2027, 1, 10),
            appointment_time='09:00', job_type='measurement', status='scheduled', assigned_to=cls.user,
        )

    def setUp(self):
        self.client.force_authenticate(self.user)
        self.url = f'/api/appointments/{self.appointment.pk}/'

    def test_reason_required_through_both_endpoints(self):
        for url, method in [(self.url, self.client.patch), (self.url + 'reschedule/', self.client.post)]:
            response = method(url, {'appointment_date': '2027-01-11', 'appointment_time': '10:00'}, format='json')
            self.assertEqual(response.status_code, 400, response.data)
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.appointment_date, date(2027, 1, 10))
        self.assertEqual(self.appointment.reschedule_history.count(), 0)

    def test_history_preserves_each_reschedule_and_actor(self):
        for day in (11, 12):
            response = self.client.post(self.url + 'reschedule/', {
                'appointment_date': f'2027-01-{day}', 'appointment_time': '10:00',
                'reschedule_reason': f'Customer requested {day}',
            }, format='json')
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.data['reschedule_reason'], f'Customer requested {day}')
        history = self.appointment.reschedule_history.all()
        self.assertEqual(history.count(), 2)
        self.assertEqual(history[0].user_id, self.user.pk)
        self.assertEqual(history[0].previous_date, date(2027, 1, 11))
        self.assertEqual(history[1].previous_date, date(2027, 1, 10))
        self.assertEqual(response.data['customer']['id'], self.customer.pk)

    def test_edit_dates_records_history(self):
        response = self.client.patch(self.url, {
            'appointment_date': '2027-01-11', 'reschedule_reason': 'Site unavailable',
        }, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['status'], 'rescheduled')
        self.assertEqual(response.data['reschedule_history'][0]['reason'], 'Site unavailable')

    def test_invalid_schedule_does_not_mutate_booking(self):
        for data in [
            {'appointment_date': 'invalid', 'appointment_time': '10:00'},
            {'appointment_date': '2027-01-11', 'appointment_time': '11:00', 'end_time': '10:00'},
            {'appointment_date': '2027-01-10', 'appointment_time': '09:00'},
        ]:
            response = self.client.post(self.url + 'reschedule/', {**data, 'reschedule_reason': 'Test'}, format='json')
            self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(self.appointment.reschedule_history.count(), 0)

    def test_status_endpoint_cannot_bypass_reschedule_reason(self):
        response = self.client.patch(self.url + 'status/', {'status': 'rescheduled'}, format='json')
        self.assertEqual(response.status_code, 400)

    def test_reschedule_preserves_duration_when_end_time_is_omitted(self):
        Appointment.objects.filter(pk=self.appointment.pk).update(end_time='10:00')
        response = self.client.post(self.url + 'reschedule/', {
            'appointment_date': '2027-01-11', 'appointment_time': '15:00', 'reschedule_reason': 'Customer request',
        }, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['end_time'], '16:00:00')
        self.assertEqual(response.data['reschedule_history'][0]['previous_end_time'], '10:00:00')

    def test_cancellation_cannot_bypass_reason_in_edit(self):
        response = self.client.patch(self.url, {'status': 'cancelled'}, format='json')
        self.assertEqual(response.status_code, 400)
        response = self.client.patch(self.url, {'status': 'cancelled', 'cancellation_reason': 'Customer request'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['cancelled_by'], self.user.pk)

    def test_attention_uses_business_day_and_clears_on_status_change(self):
        from django.utils import timezone
        from zoneinfo import ZoneInfo
        today = timezone.localdate(timezone=ZoneInfo('Asia/Dubai'))
        Appointment.objects.filter(pk=self.appointment.pk).update(appointment_date=today)
        self.assertTrue(self.client.get(self.url).data['needs_status_attention'])
        Appointment.objects.filter(pk=self.appointment.pk).update(status='rescheduled')
        self.assertFalse(self.client.get(self.url).data['needs_status_attention'])
