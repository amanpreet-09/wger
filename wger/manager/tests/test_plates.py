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
from decimal import Decimal

# Django
from django.test import SimpleTestCase
from django.urls import reverse

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.manager.plates import (
    PlateCalculatorError,
    calculate_plates,
)


def D(values):
    return [Decimal(v) for v in values]


class CalculatePlatesTestCase(SimpleTestCase):
    """
    The calculation on its own
    """

    def test_simple_kg(self):
        # 100 kg - 20 kg bar = 80 kg, 40 kg per side = 25 + 15
        result = calculate_plates(100)
        self.assertEqual(result.per_side, D(['25', '15']))
        self.assertEqual(result.achieved, Decimal(100))
        self.assertTrue(result.exact)

    def test_uses_fewest_plates(self):
        # 140 kg: 60 per side = 25 + 25 + 10 (3 plates), not 20 + 20 + 20
        result = calculate_plates(140)
        self.assertEqual(result.per_side, D(['25', '25', '10']))

    def test_small_plates(self):
        # 62.5 kg: 21.25 per side = 20 + 1.25
        result = calculate_plates('62.5')
        self.assertEqual(result.per_side, D(['20', '1.25']))
        self.assertTrue(result.exact)

    def test_empty_bar(self):
        result = calculate_plates(20)
        self.assertEqual(result.per_side, [])
        self.assertTrue(result.exact)

    def test_pounds(self):
        # 225 lb - 45 lb bar = 180 lb, 90 per side = 45 + 45
        result = calculate_plates(225, unit='lb')
        self.assertEqual(result.per_side, D(['45', '45']))
        self.assertEqual(result.bar, Decimal(45))

    def test_custom_bar(self):
        # A 15 kg women's bar: 55 kg - 15 = 40, 20 per side
        result = calculate_plates(55, bar=15)
        self.assertEqual(result.per_side, D(['20']))

    def test_not_exact_rounds_down(self):
        # 101 kg: 40.5 per side, the closest is 40 (25 + 15), so 100 kg
        result = calculate_plates(101)
        self.assertFalse(result.exact)
        self.assertEqual(result.achieved, Decimal(100))
        self.assertEqual(result.remainder, Decimal(1))

    def test_unusual_plate_set(self):
        """
        With only 20, 15 and 5 kg plates, 30 kg per side is 15 + 15.
        Always taking the biggest plate would give 20 + 5 + 5.
        """
        result = calculate_plates(80, plates=['20', '15', '5'])
        self.assertEqual(result.per_side, D(['15', '15']))

    def test_grouped(self):
        result = calculate_plates(140)
        self.assertEqual(result.grouped(), [(Decimal(25), 2), (Decimal(10), 1)])

    def test_to_dict(self):
        data = calculate_plates(100).to_dict()
        self.assertEqual(data['plates_per_side'], ['25', '15'])
        self.assertEqual(data['achieved'], '100')
        self.assertEqual(data['remainder'], '0')
        self.assertTrue(data['exact'])

    def test_errors(self):
        for kwargs in (
            {'target': 10},  # lighter than the bar
            {'target': 100, 'unit': 'stone'},
            {'target': 100, 'bar': -5},
            {'target': 5000},  # too heavy
            {'target': 'heavy'},
            {'target': 'NaN'},
            {'target': 100, 'plates': ['0']},
            {'target': 100, 'plates': []},
        ):
            with self.subTest(**kwargs), self.assertRaises(PlateCalculatorError):
                calculate_plates(**kwargs)


class PlateCalculatorPageTestCase(WgerTestCase):
    """
    The plate calculator page
    """

    def test_empty_form(self):
        response = self.client.get(reverse('manager:routine:plate-calculator'))
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context['result'])

    def test_result(self):
        response = self.client.get(
            reverse('manager:routine:plate-calculator'), {'target': '100', 'unit': 'kg'}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['result'].per_side, D(['25', '15']))
        self.assertContains(response, 'Plates for each side')

    def test_invalid_input_shows_error(self):
        response = self.client.get(
            reverse('manager:routine:plate-calculator'), {'target': '10', 'unit': 'kg'}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context['result'])
        self.assertContains(response, 'lighter than the bar')


class PlateCalculatorApiTestCase(WgerTestCase):
    """
    The /api/v2/plate-calculator/ endpoint
    """

    url = '/api/v2/plate-calculator/'

    def test_get(self):
        response = self.client.get(self.url, {'target': '100'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['plates_per_side'], ['25', '15'])
        self.assertEqual(
            response.json()['grouped'], [{'plate': '25', 'count': 1}, {'plate': '15', 'count': 1}]
        )

    def test_custom_plates(self):
        response = self.client.get(self.url, {'target': '80', 'plates': '20, 15, 5'})
        self.assertEqual(response.json()['plates_per_side'], ['15', '15'])

    def test_missing_target(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 400)
        self.assertIn('target', response.json())

    def test_lighter_than_bar(self):
        response = self.client.get(self.url, {'target': '10'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('detail', response.json())

    def test_bad_plates(self):
        response = self.client.get(self.url, {'target': '100', 'plates': '20,abc'})
        self.assertEqual(response.status_code, 400)
