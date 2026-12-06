from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from .models import Appointment, AppointmentLocation
from customers.models import Customer
from .serializers import (
    AppointmentListSerializer,
    AppointmentDetailSerializer,
    AppointmentCreateUpdateSerializer,
    AppointmentStatusUpdateSerializer,
    AppointmentAssignSerializer,
    AppointmentRescheduleInputSerializer,
)
from .services import (
    mark_appointment_cancelled,
    mark_appointment_rescheduled,
    mark_appointment_scheduled,
    record_reschedule,
)
from users.access import ensure_customer_access, is_salesman


class AppointmentViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    queryset = Appointment.objects.select_related('customer', 'assigned_to', 'created_by').prefetch_related('quotations', 'reschedule_history__user').all()

    def create(self, request, *args, **kwargs):
        response = super().create(request, *args, **kwargs)
        appointment = self.queryset.get(pk=response.data['id'])
        response.data = AppointmentDetailSerializer(appointment, context=self.get_serializer_context()).data
        return response

    def update(self, request, *args, **kwargs):
        response = super().update(request, *args, **kwargs)
        appointment = self.queryset.get(pk=response.data['id'])
        response.data = AppointmentDetailSerializer(appointment, context=self.get_serializer_context()).data
        return response
    
    def get_serializer_class(self):
        if self.action == 'list':
            return AppointmentListSerializer
        elif self.action in ['create', 'update', 'partial_update']:
            return AppointmentCreateUpdateSerializer
        else:
            return AppointmentDetailSerializer
    
    def get_queryset(self):
        queryset = super().get_queryset()
        params = self.request.query_params
        
        if is_salesman(self.request.user):
            queryset = queryset.filter(assigned_to=self.request.user)
        
        status_filter = params.get('status')
        if status_filter:
            queryset = queryset.filter(status=status_filter)

        job_type = params.get('job_type')
        if job_type:
            queryset = queryset.filter(job_type=job_type)
        
        assigned_to = params.get('assigned_to')
        if assigned_to:
            queryset = queryset.filter(assigned_to_id=assigned_to)
        
        date_from = params.get('date_from')
        if date_from:
            queryset = queryset.filter(appointment_date__gte=date_from)
        date_to = params.get('date_to')
        if date_to:
            queryset = queryset.filter(appointment_date__lte=date_to)
        
        customer = params.get('customer')
        if customer:
            queryset = queryset.filter(customer_id=customer)

        search = params.get('search', '')
        if search:
            queryset = queryset.filter(
                Q(id__icontains=search) |
                Q(title__icontains=search) |
                Q(description__icontains=search) |
                Q(customer__first_name__icontains=search) |
                Q(customer__last_name__icontains=search) |
                Q(customer__phone__icontains=search) |
                Q(customer__email__icontains=search)
            )
        
        return queryset.order_by('appointment_date', 'appointment_time')
    
    @transaction.atomic
    def perform_create(self, serializer):
        data = self.request.data
        
        customer = serializer.validated_data.get('customer_id')
        customer_phone = data.get('customer_phone')
        customer_email = data.get('customer_email')
        
        if not customer and customer_phone:
            customer = Customer.objects.filter(phone=customer_phone).first()
        
        if not customer and customer_email:
            customer = Customer.objects.filter(email__iexact=customer_email).first()

        if customer:
            ensure_customer_access(self.request.user, customer)
        
        if not customer:
            customer = Customer.objects.create(
                first_name=data.get('customer_first_name', ''),
                last_name=data.get('customer_last_name', ''),
                phone=customer_phone or '',
                email=customer_email or '',
                address_line_1=data.get('customer_address', ''),
                city=data.get('customer_city', ''),
                country=data.get('customer_country', 'UAE'),
                notes=data.get('customer_notes', ''),
                created_by=self.request.user
            )
        
        # New appointments stay pending until scheduling
        assignment = {'assigned_to': self.request.user} if is_salesman(self.request.user) else {}
        appointment = serializer.save(
            customer=customer,
            created_by=self.request.user,
            status='pending',
            **assignment,
        )
        
        location_data = {
            'appointment': appointment,
            'building_name': data.get('location_building', ''),
            'unit_number': data.get('location_unit', ''),
            'full_address': data.get('location_full_address', ''),
            'coordinates': data.get('location_coordinates'),
            'additional_instructions': data.get('location_instructions', ''),
            'location_status': data.get('location_status', 'not_set')
        }
        AppointmentLocation.objects.create(**location_data)

        # If created already assigned, treat that as scheduling
        if appointment.assigned_to_id:
            mark_appointment_scheduled(appointment)
            appointment.refresh_from_db()
            serializer.instance = appointment
        
        return appointment
        
    @transaction.atomic
    def perform_update(self, serializer):
        appointment = self.get_object()
        old_date = appointment.appointment_date
        old_time = appointment.appointment_time
        old_assigned = appointment.assigned_to_id
        old_end_time = appointment.end_time
        old_status = appointment.status

        appointment = serializer.save()

        data = self.request.data
        if hasattr(appointment, 'location'):
            location = appointment.location
            if 'location_building' in data:
                location.building_name = data.get('location_building', location.building_name)
            if 'location_unit' in data:
                location.unit_number = data.get('location_unit', location.unit_number)
            if 'location_full_address' in data:
                location.full_address = data.get('location_full_address', location.full_address)
            if 'location_coordinates' in data:
                location.coordinates = data.get('location_coordinates', location.coordinates)
            if 'location_instructions' in data:
                location.additional_instructions = data.get('location_instructions', location.additional_instructions)
            location.save()

        if appointment.status == 'cancelled':
            if old_status != 'cancelled':
                mark_appointment_cancelled(
                    appointment, reason=serializer.validated_data.get('cancellation_reason', ''), user=self.request.user,
                )
            return

        date_changed = (
            appointment.appointment_date != old_date
            or appointment.appointment_time != old_time
            or appointment.end_time != old_end_time
        )
        if date_changed:
            record_reschedule(
                appointment, previous_date=old_date, previous_time=old_time, previous_end_time=old_end_time,
                reason=(serializer.validated_data.get('reschedule_reason') or serializer.validated_data.get('reason') or '').strip(),
                user=self.request.user,
            )
            return

        # Assigning a salesman schedules a pending appointment
        if appointment.assigned_to_id and appointment.assigned_to_id != old_assigned:
            mark_appointment_scheduled(appointment)

    @action(detail=True, methods=['patch'], url_path='status')
    def update_status(self, request, pk=None):
        appointment = self.get_object()
        
        if request.user.role and request.user.role.name == 'Salesman' and appointment.assigned_to != request.user:
            return Response({
                'error': 'You can only update status for appointments assigned to you.'
            }, status=status.HTTP_403_FORBIDDEN)

        if appointment.status == 'cancelled' and request.data.get('status') != 'cancelled':
            return Response({
                'error': 'Cancelled appointments cannot change status.'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        serializer = AppointmentStatusUpdateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        data = serializer.validated_data
        new_status = data['status']

        # quoted is set automatically when a quotation is created
        if new_status == 'quoted':
            return Response({
                'error': 'quoted is set automatically when a quotation is created for this appointment.'
            }, status=status.HTTP_400_BAD_REQUEST)

        if new_status == 'cancelled':
            mark_appointment_cancelled(
                appointment,
                reason=data.get('cancellation_reason', 'No reason provided'),
                user=request.user,
            )
        elif new_status == 'scheduled':
            appointment.cancellation_reason = ''
            appointment.cancelled_at = None
            appointment.cancelled_by = None
            appointment.status = 'scheduled'
            appointment.save()
        elif new_status == 'rescheduled':
            return Response({'error': 'Use reschedule with a new date/time and a reason.'}, status=status.HTTP_400_BAD_REQUEST)
        elif new_status == 'pending':
            appointment.cancellation_reason = ''
            appointment.cancelled_at = None
            appointment.cancelled_by = None
            appointment.status = 'pending'
            appointment.save()
        
        detail_serializer = AppointmentDetailSerializer(appointment)
        return Response(detail_serializer.data)
    
    @action(detail=True, methods=['patch'], url_path='assign')
    def assign_salesman(self, request, pk=None):
        appointment = self.get_object()

        if appointment.status == 'cancelled':
            return Response({
                'error': 'Cannot assign a cancelled appointment.'
            }, status=status.HTTP_400_BAD_REQUEST)

        serializer = AppointmentAssignSerializer(data=request.data)
        
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        if is_salesman(request.user) and serializer.validated_data['assigned_to'] != request.user:
            return Response({'error': 'Salesmen cannot reassign appointments to another user.'}, status=status.HTTP_403_FORBIDDEN)

        appointment.assigned_to = serializer.validated_data['assigned_to']
        appointment.save(update_fields=['assigned_to', 'updated_at'])
        mark_appointment_scheduled(appointment)
        
        detail_serializer = AppointmentDetailSerializer(appointment)
        return Response(detail_serializer.data)
    
    @action(detail=False, methods=['get'], url_path='my')
    def my_appointments(self, request):
        queryset = Appointment.objects.filter(assigned_to=request.user).order_by('appointment_date', 'appointment_time')
        
        status_filter = request.query_params.get('status')
        if status_filter:
            queryset = queryset.filter(status=status_filter)
        
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = AppointmentListSerializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = AppointmentListSerializer(queryset, many=True)
        return Response(serializer.data)
    
    @action(detail=False, methods=['get'], url_path='stats')
    def stats(self, request):
        queryset = self.get_queryset()
        
        status_counts = {}
        for status_choice in Appointment.STATUS_CHOICES:
            status_code = status_choice[0]
            count = queryset.filter(status=status_code).count()
            if count > 0:
                status_counts[status_code] = count
        
        return Response({
            'total': queryset.count(),
            'by_status': status_counts,
            'today': queryset.filter(appointment_date=timezone.now().date()).count(),
            'upcoming': queryset.filter(
                appointment_date__gte=timezone.now().date(),
                status__in=['pending', 'scheduled', 'rescheduled']
            ).count()
        })
    
    @action(detail=True, methods=['post'], url_path='reschedule')
    @transaction.atomic
    def reschedule(self, request, pk=None):
        appointment = self.get_object()

        if appointment.status == 'cancelled':
            return Response({
                'error': 'Cannot reschedule a cancelled appointment.'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        input_serializer = AppointmentRescheduleInputSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        data = input_serializer.validated_data
        if all(data.get(key, getattr(appointment, key)) == getattr(appointment, key)
               for key in ('appointment_date', 'appointment_time', 'end_time')):
            return Response({'error': 'Choose a new date or time when rescheduling.'}, status=status.HTTP_400_BAD_REQUEST)
        serializer = AppointmentCreateUpdateSerializer(
            appointment, data=data, partial=True, context=self.get_serializer_context(),
        )
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        appointment.refresh_from_db()
        detail_serializer = AppointmentDetailSerializer(appointment, context=self.get_serializer_context())
        return Response(detail_serializer.data)
    
    def destroy(self, request, *args, **kwargs):
        appointment = self.get_object()
        mark_appointment_cancelled(
            appointment,
            reason='Deleted by user',
            user=request.user,
        )
        
        return Response({
            'message': f'Appointment {appointment.id} has been cancelled.',
            'appointment': AppointmentDetailSerializer(appointment).data
        }, status=status.HTTP_200_OK)
