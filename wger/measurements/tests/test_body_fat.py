# This file is part of wger Workout Manager.
#
# wger Workout Manager is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# wger Workout Manager is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with Workout Manager.  If not, see <http://www.gnu.org/licenses/>.

# Standard Library
import datetime
from decimal import Decimal

# Django
from django.contrib.auth.models import User
from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import timezone

# Third Party
from rest_framework import status

# wger
from wger.core.models import UserProfile
from wger.measurements.dynamic.types import navy_body_fat
from wger.measurements.models import (
    Category,
    Measurement,
)
from wger.measurements.tests.test_dynamic import DynamicMeasurementTestCase


MALE = UserProfile.GENDER_MALE
FEMALE = UserProfile.GENDER_FEMALE


class NavyFormulaTestCase(SimpleTestCase):
    """
    The formula on its own, checked against hand-calculated values
    """

    def test_male(self):
        # 180 cm, waist 90, neck 40
        self.assertEqual(
            navy_body_fat(MALE, Decimal(180), Decimal(90), Decimal(40)),
            Decimal('18.37'),
        )

    def test_smaller_waist_means_less_fat(self):
        self.assertEqual(
            navy_body_fat(MALE, Decimal(180), Decimal(85), Decimal(40)),
            Decimal('14.53'),
        )

    def test_female_uses_hip(self):
        # 180 cm, waist 75, hip 100, neck 33
        self.assertEqual(
            navy_body_fat(FEMALE, Decimal(180), Decimal(75), Decimal(33), Decimal(100)),
            Decimal('25.59'),
        )

    def test_female_without_hip(self):
        self.assertIsNone(navy_body_fat(FEMALE, Decimal(180), Decimal(75), Decimal(33)))

    def test_neck_wider_than_waist(self):
        self.assertIsNone(navy_body_fat(MALE, Decimal(180), Decimal(40), Decimal(45)))

    def test_impossible_result(self):
        # A waist only slightly larger than the neck gives a negative percentage
        self.assertIsNone(navy_body_fat(MALE, Decimal(180), Decimal(41), Decimal(40)))

    def test_no_height(self):
        self.assertIsNone(navy_body_fat(MALE, Decimal(0), Decimal(90), Decimal(40)))


class BodyFatCategoryTestCase(DynamicMeasurementTestCase):
    """
    The calculated body fat category (user 'test' is male, 180 cm)
    """

    def setUp(self):
        super().setUp()
        self.waist = Category.objects.create(user=self.user, name='Waist', unit='cm')
        self.neck = Category.objects.create(user=self.user, name='Neck', unit='cm')
        self.hip = Category.objects.create(user=self.user, name='Hip', unit='cm')

    def add(self, category, value, days_ago=0) -> Measurement:
        with self.captureOnCommitCallbacks(execute=True):
            return Measurement.objects.create(
                category=category,
                date=timezone.now() - datetime.timedelta(days=days_ago),
                value=Decimal(value),
            )

    def params(self, hip=False):
        params = {
            'waist_category_id': str(self.waist.pk),
            'neck_category_id': str(self.neck.pk),
        }
        if hip:
            params['hip_category_id'] = str(self.hip.pk)
        return params

    def enable(self, hip=False) -> Category:
        with self.captureOnCommitCallbacks(execute=True):
            return Category.objects.create(
                user=self.user,
                name='Body fat',
                unit='%',
                dynamic_type=Category.DynamicType.BODY_FAT,
                dynamic_params=self.params(hip),
            )

    def set_gender(self, gender):
        profile = self.user.userprofile
        profile.gender = gender
        with self.captureOnCommitCallbacks(execute=True):
            profile.save()

    def test_backfill_one_row_per_waist_entry(self):
        """
        Enabling the category calculates a value for every waist entry
        """
        self.add(self.neck, '40.00', days_ago=20)
        self.add(self.waist, '90.00', days_ago=10)
        self.add(self.waist, '85.00')

        rows = self.calculated_rows(self.enable())

        self.assertEqual([r.value for r in rows], [Decimal('18.37'), Decimal('14.53')])

    def test_new_waist_entry_adds_a_row(self):
        """
        A new waist measurement is picked up automatically
        """
        self.add(self.neck, '40.00', days_ago=5)
        category = self.enable()
        self.assertEqual(self.calculated_rows(category).count(), 0)

        self.add(self.waist, '90.00')

        self.assertEqual(self.calculated_rows(category)[0].value, Decimal('18.37'))

    def test_uses_latest_neck_measured_before(self):
        """
        Each waist entry is paired with the newest neck entry up to that day,
        not with one measured later
        """
        self.add(self.neck, '40.00', days_ago=30)
        self.add(self.waist, '90.00', days_ago=10)
        self.add(self.neck, '45.00', days_ago=5)
        self.add(self.waist, '95.00')

        rows = self.calculated_rows(self.enable())

        # 90 - 40 = 50 and 95 - 45 = 50: both girths are the same
        self.assertEqual([r.value for r in rows], [Decimal('18.37'), Decimal('18.37')])

    def test_waist_without_earlier_neck_is_skipped(self):
        self.add(self.waist, '90.00', days_ago=10)
        self.add(self.neck, '40.00')

        self.assertEqual(self.calculated_rows(self.enable()).count(), 0)

    def test_inches_are_converted(self):
        """
        A waist measured in inches is read as centimeters
        """
        self.waist.unit = 'in'
        self.waist.save()
        self.add(self.neck, '40.00', days_ago=1)
        self.add(self.waist, '34.00')

        # 34 in = 86.36 cm
        self.assertEqual(self.calculated_rows(self.enable())[0].value, Decimal('15.61'))

    def test_female_needs_hip(self):
        self.set_gender(FEMALE)
        self.add(self.neck, '33.00', days_ago=1)
        self.add(self.waist, '75.00')

        self.assertEqual(self.calculated_rows(self.enable()).count(), 0)

    def test_female_with_hip(self):
        self.set_gender(FEMALE)
        self.add(self.neck, '33.00', days_ago=1)
        self.add(self.hip, '100.00', days_ago=1)
        self.add(self.waist, '75.00')

        self.assertEqual(self.calculated_rows(self.enable(hip=True))[0].value, Decimal('25.59'))

    def test_gender_change_recalculates(self):
        """
        The profile is a dependency: changing it updates the stored values
        """
        self.add(self.neck, '33.00', days_ago=1)
        self.add(self.hip, '100.00', days_ago=1)
        self.add(self.waist, '75.00')
        category = self.enable(hip=True)
        male_value = self.calculated_rows(category)[0].value

        self.set_gender(FEMALE)

        self.assertNotEqual(self.calculated_rows(category)[0].value, male_value)
        self.assertEqual(self.calculated_rows(category)[0].value, Decimal('25.59'))

    def test_no_height_no_rows(self):
        profile = self.user.userprofile
        profile.height = None
        profile.save()
        self.add(self.neck, '40.00', days_ago=1)
        self.add(self.waist, '90.00')

        self.assertEqual(self.calculated_rows(self.enable()).count(), 0)

    # The REST API

    def post(self, params):
        self.user_login('test')
        return self.client.post(
            reverse('measurement-category-list'),
            {'name': 'Body fat', 'unit': '%', 'dynamic_type': 'BODY_FAT', 'dynamic_params': params},
            content_type='application/json',
        )

    def test_api_create(self):
        self.add(self.neck, '40.00', days_ago=1)
        self.add(self.waist, '90.00')

        with self.captureOnCommitCallbacks(execute=True):
            response = self.post(self.params())

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        category = Category.objects.get(pk=response.data['id'])
        self.assertEqual(self.calculated_rows(category)[0].value, Decimal('18.37'))

    def test_api_requires_neck(self):
        response = self.post({'waist_category_id': str(self.waist.pk)})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_api_refuses_foreign_category(self):
        admin = User.objects.get(username='admin')
        foreign = Category.objects.create(user=admin, name='Neck', unit='cm')

        response = self.post(
            {
                'waist_category_id': str(self.waist.pk),
                'neck_category_id': str(foreign.pk),
            }
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('dynamic_params', response.data)

    def test_api_refuses_non_length_category(self):
        kilos = Category.objects.create(user=self.user, name='Dumbbells', unit='kg')

        response = self.post(
            {
                'waist_category_id': str(self.waist.pk),
                'neck_category_id': str(kilos.pk),
            }
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_api_refuses_same_category_twice(self):
        response = self.post(
            {
                'waist_category_id': str(self.waist.pk),
                'neck_category_id': str(self.waist.pk),
            }
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_api_refuses_unknown_param(self):
        response = self.post(self.params() | {'shoulder_category_id': str(self.hip.pk)})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
