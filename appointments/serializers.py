from rest_framework import serializers
from django.contrib.auth import get_user_model
from .models import Appointment, AppointmentLocation, AppointmentReschedule
from customers.models import Customer
from customers.serializers import CustomerSerializer
from users.access import ensure_customer_access, is_salesman
from zoneinfo import ZoneInfo
from django.conf import settings
from django.utils import timezone
from datetime import datetime

User = get_user_model()


class AppointmentRescheduleSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source='user.full_name', read_only=True, default='')

    class Meta:
        model = AppointmentReschedule
        fields = ['id', 'reason', 'previous_date', 'previous_time', 'previous_end_time',
                  'new_date', 'new_time', 'new_end_time', 'user', 'user_name', 'created_at']
        read_only_fields = fields


class AppointmentAttentionMixin:
    def get_has_quotation(self, obj):
        return any(quotation.status != 'cancelled' for quotation in obj.quotations.all())

    def get_needs_status_attention(self, obj):
        today = timezone.localdate(timezone=ZoneInfo(settings.BUSINESS_TIME_ZONE))
        return bool(obj.assigned_to_id and obj.appointment_date == today
                    and obj.status in ('pending', 'scheduled')
                    and not self.get_has_quotation(obj))


class AppointmentLocationSerializer(serializers.ModelSerializer):
    class Meta:
        model = AppointmentLocation
        fields = [
            'id', 'building_name', 'unit_number', 'full_address',
            'coordinates', 'additional_instructions', 'location_status'
        ]
        read_only_fields = ['id']


class AppointmentListSerializer(AppointmentAttentionMixin, serializers.ModelSerializer):
    needs_status_attention = serializers.SerializerMethodField()
    has_quotation = serializers.SerializerMethodField()
    customer_name = serializers.SerializerMethodField()
    customer_phone = serializers.SerializerMethodField()
    assigned_to_name = serializers.SerializerMethodField()
    assigned_to_username = serializers.SerializerMethodField()
    location_full_address = serializers.SerializerMethodField()
    
    class Meta:
        model = Appointment
        fields = [
            'id', 'customer', 'customer_name', 'customer_phone',
            'title', 'description', 'appointment_date', 'appointment_time', 'end_time',
            'job_type', 'status', 'assigned_to', 'assigned_to_name', 'assigned_to_username',
            'location_full_address', 'created_at', 'updated_at', 'needs_status_attention', 'has_quotation'
        ]

    def get_has_quotation(self, obj):
        return super().get_has_quotation(obj)
    
    def get_customer_name(self, obj):
        return obj.customer.full_name if obj.customer else ''
    
    def get_customer_phone(self, obj):
        return obj.customer.phone if obj.customer else ''
    
    def get_assigned_to_name(self, obj):
        if obj.assigned_to:
            return obj.assigned_to.full_name or obj.assigned_to.email
        return None
    
    def get_assigned_to_username(self, obj):
        if obj.assigned_to:
            # Since USERNAME_FIELD is email, use email as username
            return obj.assigned_to.email
        return None
    
    def get_location_full_address(self, obj):
        if hasattr(obj, 'location'):
            return obj.location.full_address
        return None


class AppointmentDetailSerializer(AppointmentAttentionMixin, serializers.ModelSerializer):
    needs_status_attention = serializers.SerializerMethodField()
    has_quotation = serializers.SerializerMethodField()
    reschedule_history = AppointmentRescheduleSerializer(many=True, read_only=True)
    reschedule_reason = serializers.SerializerMethodField()
    customer = CustomerSerializer(read_only=True)
    location = AppointmentLocationSerializer(read_only=True)
    assigned_to_name = serializers.SerializerMethodField()
    assigned_to_username = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()
    created_by_username = serializers.SerializerMethodField()
    cancelled_by_name = serializers.SerializerMethodField()
    
    class Meta:
        model = Appointment
        fields = [
            'id', 'customer', 'title', 'description',
            'appointment_date', 'appointment_time', 'end_time',
            'job_type', 'status', 'assigned_to', 'assigned_to_name', 'assigned_to_username',
            'created_by', 'created_by_name', 'created_by_username', 
            'created_at', 'updated_at',
            'cancellation_reason', 'cancelled_at', 'cancelled_by', 'cancelled_by_name',
            'location', 'needs_status_attention', 'reschedule_reason', 'reschedule_history', 'has_quotation'
        ]
        read_only_fields = [
            'id', 'created_by', 'created_at', 'updated_at', 'cancelled_at', 'cancelled_by'
        ]

    def get_reschedule_reason(self, obj):
        latest = obj.reschedule_history.first()
        return latest.reason if latest else ''
    
    def get_assigned_to_name(self, obj):
        if obj.assigned_to:
            return obj.assigned_to.full_name or obj.assigned_to.email
        return None
    
    def get_assigned_to_username(self, obj):
        if obj.assigned_to:
            # Since USERNAME_FIELD is email, use email as username
            return obj.assigned_to.email
        return None
    
    def get_created_by_name(self, obj):
        if obj.created_by:
            return obj.created_by.full_name or obj.created_by.email
        return None
    
    def get_created_by_username(self, obj):
        if obj.created_by:
            return obj.created_by.email
        return None
    
    def get_cancelled_by_name(self, obj):
        if obj.cancelled_by:
            return obj.cancelled_by.full_name or obj.cancelled_by.email
        return None


class AppointmentCreateUpdateSerializer(serializers.ModelSerializer):
    customer_id = serializers.PrimaryKeyRelatedField(queryset=Customer.objects.all(), write_only=True, required=False)
    reschedule_reason = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=500)
    reason = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=500)
    cancellation_reason = serializers.CharField(write_only=True, required=False, allow_blank=True)
    # Customer fields
    customer_first_name = serializers.CharField(write_only=True, required=False)
    customer_last_name = serializers.CharField(write_only=True, required=False)
    customer_phone = serializers.CharField(write_only=True, required=False)
    customer_email = serializers.EmailField(write_only=True, required=False, allow_blank=True)
    customer_address = serializers.CharField(write_only=True, required=False, allow_blank=True)
    customer_city = serializers.CharField(write_only=True, required=False, allow_blank=True)
    customer_source = serializers.CharField(write_only=True, required=False, default='walk_in')
    
    # Location fields
    location_building = serializers.CharField(write_only=True, required=False, allow_blank=True)
    location_unit = serializers.CharField(write_only=True, required=False, allow_blank=True)
    location_full_address = serializers.CharField(write_only=True, required=False, allow_blank=True)
    location_coordinates = serializers.JSONField(write_only=True, required=False, allow_null=True)
    location_instructions = serializers.CharField(write_only=True, required=False, allow_blank=True)
    
    class Meta:
        model = Appointment
        fields = [
            'id', 'customer', 'title', 'description',
            'appointment_date', 'appointment_time', 'end_time',
            'job_type', 'status', 'assigned_to',
            'customer_first_name', 'customer_last_name', 'customer_phone', 
            'customer_email', 'customer_address', 'customer_city', 'customer_source',
            'location_building', 'location_unit', 'location_full_address',
            'location_coordinates', 'location_instructions', 'customer_id',
            'reschedule_reason', 'reason', 'cancellation_reason'
        ]
        read_only_fields = ['id', 'customer']
    
    def validate(self, data):
        user = self.context['request'].user
        if data.get('customer_id'):
            ensure_customer_access(user, data['customer_id'])
            if self.instance and data['customer_id'].pk != self.instance.customer_id:
                raise serializers.ValidationError({'customer_id': 'The customer cannot be changed.'})
        if is_salesman(user) and 'assigned_to' in data and data['assigned_to'] != user:
            raise serializers.ValidationError({'assigned_to': 'Salesmen can only assign appointments to themselves.'})
        start = data.get('appointment_time', getattr(self.instance, 'appointment_time', None))
        if self.instance and start != self.instance.appointment_time and 'end_time' not in data and self.instance.end_time:
            previous_start = datetime.combine(self.instance.appointment_date, self.instance.appointment_time)
            previous_end = datetime.combine(self.instance.appointment_date, self.instance.end_time)
            new_start = datetime.combine(data.get('appointment_date', self.instance.appointment_date), start)
            new_end = new_start + (previous_end - previous_start)
            if new_end.date() != new_start.date():
                raise serializers.ValidationError({'end_time': 'The appointment must end on the same day.'})
            data['end_time'] = new_end.time()
        end = data.get('end_time', getattr(self.instance, 'end_time', None))
        if start and end:
            if end <= start:
                raise serializers.ValidationError({
                    'end_time': 'End time must be after start time.'
                })
        if self.instance:
            changed = any(key in data and data[key] != getattr(self.instance, key)
                          for key in ('appointment_date', 'appointment_time', 'end_time'))
            if self.instance.status == 'cancelled' and (changed or data.get('status', 'cancelled') != 'cancelled'):
                raise serializers.ValidationError({'status': 'Cancelled appointments cannot be rescheduled or reopened.'})
            reason = (data.get('reschedule_reason') or data.get('reason') or '').strip()
            if changed and not reason:
                raise serializers.ValidationError({'reschedule_reason': 'Reason is required when rescheduling an appointment.'})
            if data.get('status') == 'rescheduled' and not changed:
                raise serializers.ValidationError({'appointment_date': 'Choose a new date or time when rescheduling.'})
            if data.get('status') == 'quoted' and not self.instance.quotations.exclude(status='cancelled').exists():
                raise serializers.ValidationError({'status': 'Quoted status is set by quotation creation.'})
        if data.get('status') == 'cancelled' and not (data.get('cancellation_reason') or '').strip():
            raise serializers.ValidationError({'cancellation_reason': 'Reason is required when cancelling an appointment.'})
        return data
    
    def validate_assigned_to(self, value):
        if value:
            try:
                user = User.objects.get(id=value.id, is_active=True)
                # if user.role and user.role.name not in ['Admin', 'Salesman']:
                #     raise serializers.ValidationError("User must be a salesman or admin.")
                # return user
            except User.DoesNotExist:
                raise serializers.ValidationError("User does not exist.")
        return value
    
    def create(self, validated_data):
        extra_fields = [
            'customer_first_name', 'customer_last_name', 'customer_phone', 
            'customer_email', 'customer_address', 'customer_city', 'customer_source',
            'location_building', 'location_unit', 'location_full_address',
            'location_coordinates', 'location_instructions', 'customer_id', 'reschedule_reason', 'reason', 'cancellation_reason'
        ]
        
        for field in extra_fields:
            validated_data.pop(field, None)
        
        return Appointment.objects.create(**validated_data)
    
    def update(self, instance, validated_data):
        extra_fields = [
            'customer_first_name', 'customer_last_name', 'customer_phone', 
            'customer_email', 'customer_address', 'customer_city', 'customer_source',
            'location_building', 'location_unit', 'location_full_address',
            'location_coordinates', 'location_instructions', 'customer_id', 'reschedule_reason', 'reason', 'cancellation_reason'
        ]
        
        for field in extra_fields:
            validated_data.pop(field, None)
        
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        return instance


class AppointmentStatusUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Appointment.STATUS_CHOICES, required=True)
    cancellation_reason = serializers.CharField(required=False, allow_blank=True)
    
    def validate(self, data):
        if data['status'] == 'cancelled' and not data.get('cancellation_reason'):
            raise serializers.ValidationError({
                'cancellation_reason': 'Reason is required when cancelling an appointment.'
            })
        return data


class AppointmentRescheduleInputSerializer(serializers.Serializer):
    appointment_date = serializers.DateField()
    appointment_time = serializers.TimeField()
    end_time = serializers.TimeField(required=False, allow_null=True)
    reschedule_reason = serializers.CharField(required=False, allow_blank=True, max_length=500)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=500)

    def validate(self, data):
        data['reschedule_reason'] = (data.get('reschedule_reason') or data.get('reason') or '').strip()
        if not data['reschedule_reason']:
            raise serializers.ValidationError({'reschedule_reason': 'Reason is required when rescheduling an appointment.'})
        return data


class AppointmentAssignSerializer(serializers.Serializer):
    assigned_to = serializers.IntegerField(required=True)
    
    def validate_assigned_to(self, value):
        try:
            user = User.objects.get(id=value, is_active=True)
            if user.role and user.role.name not in ['Admin', 'Salesman']:
                raise serializers.ValidationError("User must be a salesman or admin.")
            return user
        except User.DoesNotExist:
            raise serializers.ValidationError("User does not exist.")
