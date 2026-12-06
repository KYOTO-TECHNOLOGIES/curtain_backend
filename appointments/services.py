"""Appointment status transition helpers."""


def can_auto_update_status(appointment):
    """Cancelled appointments are never auto-updated."""
    return appointment.status != 'cancelled'


def mark_appointment_scheduled(appointment, save=True):
    """pending ? scheduled when the appointment is scheduled/assigned."""
    if not can_auto_update_status(appointment):
        return appointment
    if appointment.status in ('pending',):
        appointment.status = 'scheduled'
        if save:
            appointment.save(update_fields=['status', 'updated_at'])
    return appointment


def mark_appointment_rescheduled(appointment, save=True):
    """Any non-cancelled appointment becomes rescheduled when date/time changes."""
    if not can_auto_update_status(appointment):
        return appointment
    if appointment.status != 'rescheduled':
        appointment.status = 'rescheduled'
        if save:
            appointment.save(update_fields=['status', 'updated_at'])
    return appointment


def mark_appointment_quoted(appointment, save=True):
    """Mark appointment quoted when a quotation is linked (unless cancelled)."""
    if not can_auto_update_status(appointment):
        return appointment
    if appointment.status != 'quoted':
        appointment.status = 'quoted'
        if save:
            appointment.save(update_fields=['status', 'updated_at'])
    return appointment


def mark_appointment_cancelled(appointment, *, reason='', user=None, save=True):
    from django.utils import timezone

    appointment.status = 'cancelled'
    appointment.cancellation_reason = reason or appointment.cancellation_reason or 'Cancelled'
    appointment.cancelled_at = timezone.now()
    if user is not None:
        appointment.cancelled_by = user
    if save:
        appointment.save()
    return appointment


def record_reschedule(appointment, *, previous_date, previous_time, previous_end_time, reason, user):
    from .models import AppointmentReschedule

    mark_appointment_rescheduled(appointment)
    return AppointmentReschedule.objects.create(
        appointment=appointment, reason=reason,
        previous_date=previous_date, previous_time=previous_time, previous_end_time=previous_end_time,
        new_date=appointment.appointment_date, new_time=appointment.appointment_time,
        new_end_time=appointment.end_time, user=user,
    )
