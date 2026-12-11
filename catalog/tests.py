from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .models import ChargeTemplate, MotorType, WorkType


User = get_user_model()


class CatalogApiTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="catalog@example.com",
            password="catalogpass123",
            is_staff=True,
        )
        self.client.force_authenticate(user=self.user)

    def test_flat_scope_can_be_created_reopened_and_edited(self):
        features = {'motor': False, 'charges': False, 'images': True, 'draw': False, 'pelmet': False}
        response = self.client.post(reverse('work-type-list'), {
            'name': 'Sofa', 'pricing_unit': 'flat', 'features': features,
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        scope_id = response.data['id']
        detail = reverse('work-type-detail', args=[scope_id])
        self.assertEqual(self.client.get(detail).data['pricing_unit'], 'flat')
        self.assertEqual(self.client.get(detail).data['features'], features)
        for unit in ('m', 'm2', 'flat'):
            response = self.client.patch(detail, {'pricing_unit': unit}, format='json')
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.data['pricing_unit'], unit)
            self.assertEqual(response.data['features'], features)
        self.assertEqual(WorkType.objects.get(pk=scope_id).pricing_unit, 'flat')
        response = self.client.patch(detail, {'pricing_unit': 'invalid'}, format='json')
        self.assertEqual(response.status_code, 400, response.data)

    def test_work_types_list_endpoint(self):
        WorkType.objects.create(name="Roller", pricing_unit="m2")

        response = self.client.get(reverse("work-type-list"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)
        body = response.json()[0]
        self.assertEqual(body["name"], "Roller")
        self.assertEqual(
            body["features"],
            {
                "motor": False,
                "charges": False,
                "images": False,
                "draw": False,
                "pelmet": False,
            },
        )
        self.assertEqual(body["motor_ids"], [])
        self.assertEqual(body["charge_ids"], [])

    def test_work_type_includes_selected_global_motors_and_charges(self):
        american = MotorType.objects.create(name="American Battery Motor", price_per_m2="180.00")
        chinese = MotorType.objects.create(name="Chinee Battery Motor", price_per_m2="120.00")
        manual = ChargeTemplate.objects.create(
            name="Manual Control",
            price="60.00",
            unit="m2",
            kind="manual",
            description="Charged per m² when the control type is Manual",
        )
        pelmet = ChargeTemplate.objects.create(
            name="Pelmet",
            price="90.00",
            unit="/m",
            kind="pelmet",
            description="Charged per running metre",
        )

        response = self.client.post(
            reverse("work-type-list"),
            {
                "name": "Curtain&Blinds",
                "pricing_unit": "m2",
                "features": {
                    "motor": True,
                    "charges": True,
                    "images": True,
                    "draw": True,
                    "pelmet": True,
                },
                "motor_ids": [american.id],
                "charge_ids": [manual.id, pelmet.id],
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data["motor_ids"], [american.id])
        self.assertEqual(response.data["motors"][0]["price_per_m2"], "180.00")
        self.assertEqual(response.data["charges"][0]["unit"], "m2")
        self.assertEqual(
            sorted(response.data["charge_ids"]),
            sorted([manual.id, pelmet.id]),
        )
        self.assertNotIn(chinese.id, response.data["motor_ids"])

        work_type_id = response.data["id"]
        motors = self.client.get(reverse("motor-type-list"), {"work_type": work_type_id})
        self.assertEqual(motors.status_code, status.HTTP_200_OK)
        self.assertEqual([row["id"] for row in motors.json()], [american.id])

        global_motors = self.client.get(reverse("motor-type-list"))
        self.assertEqual(len(global_motors.json()), 2)

        charges = self.client.get(reverse("charge-template-list"), {"work_type": work_type_id})
        self.assertEqual(
            sorted(row["id"] for row in charges.json()),
            sorted([manual.id, pelmet.id]),
        )

    def test_motors_rejected_when_work_type_feature_is_off(self):
        motor = MotorType.objects.create(name="American Rechargeable Motor", price_per_m2="220.00")

        response = self.client.post(
            reverse("work-type-list"),
            {
                "name": "Wallpaper",
                "pricing_unit": "m2",
                "features": {"motor": False},
                "motor_ids": [motor.id],
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("motor_ids", response.data)

    def test_turning_motor_off_clears_included_motors(self):
        motor = MotorType.objects.create(name="American Battery Motor", price_per_m2="180.00")
        work_type = WorkType.objects.create(
            name="Curtain&Blinds",
            pricing_unit="m2",
            features={"motor": True, "charges": False, "images": False, "draw": False, "pelmet": False},
        )
        work_type.motors.add(motor)

        response = self.client.patch(
            reverse("work-type-detail", args=[work_type.id]),
            {"features": {"motor": False}},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertFalse(response.data["features"]["motor"])
        self.assertEqual(response.data["motor_ids"], [])
        self.assertFalse(work_type.motors.exists())

        filtered = self.client.get(reverse("motor-type-list"), {"work_type": work_type.id})
        self.assertEqual(filtered.json(), [])

    def test_feature_filter_lists_work_types_with_motors_enabled(self):
        WorkType.objects.create(name="Curtain&Blinds", features={"motor": True})
        WorkType.objects.create(name="Wallpaper", features={"motor": False})

        response = self.client.get(reverse("work-type-list"), {"feature": "motor"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([row["name"] for row in response.json()], ["Curtain&Blinds"])
