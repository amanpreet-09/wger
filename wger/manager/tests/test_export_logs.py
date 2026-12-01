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
import csv
import datetime
import io
from decimal import Decimal

# Django
from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.manager.models import WorkoutLog
from wger.manager.views.export import csv_safe


class CsvSafeTestCase(WgerTestCase):
    def test_formula_is_neutralised(self):
        self.assertEqual(csv_safe('=1+1'), "'=1+1")
        self.assertEqual(csv_safe('@SUM(A1)'), "'@SUM(A1)")
        self.assertEqual(csv_safe('-cmd'), "'-cmd")

    def test_normal_text_unchanged(self):
        self.assertEqual(csv_safe('Felt strong'), 'Felt strong')
        self.assertEqual(csv_safe(''), '')
        self.assertEqual(csv_safe(Decimal('-1')), Decimal('-1'))


class ExportWorkoutLogsTestCase(WgerTestCase):
    """
    Exporting the logged sets of the user as a CSV file
    """

    def setUp(self):
        super().setUp()
        self.user = User.objects.get(username='test')
        self.url = reverse('manager:routine:export-logs-csv')

    def rows(self, response) -> list[list[str]]:
        return list(csv.reader(io.StringIO(response.content.decode('utf-8'))))

    def make_log(self, days_ago, **kwargs):
        log = WorkoutLog(
            user=self.user,
            exercise_id=1,
            date=timezone.now() - datetime.timedelta(days=days_ago),
            **kwargs,
        )
        log.save()
        return log

    def test_anonymous_is_redirected(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_export(self):
        self.user_login('test')
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'text/csv; charset=utf-8')
        self.assertIn('attachment; filename=workout-log-', response['Content-Disposition'])

        rows = self.rows(response)
        self.assertEqual(rows[0][:3], ['Date', 'Time', 'Exercise'])

        # The one log of user 'test' in the fixtures: 8 x 30 kg
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][0], '2025-11-01')
        self.assertEqual(rows[1][2], 'Very cool exercise')
        self.assertEqual(rows[1][4], '8.00')
        self.assertEqual(rows[1][5], 'Repetitions')
        self.assertEqual(rows[1][6], '30.00')
        self.assertEqual(rows[1][7], 'kg')

    def test_only_own_logs(self):
        """
        The logs of other users are never exported
        """
        self.user_login('test')
        rows = self.rows(self.client.get(self.url))
        own = WorkoutLog.objects.filter(user=self.user).count()

        self.assertEqual(len(rows) - 1, own)
        self.assertLess(own, WorkoutLog.objects.count())

    def test_sorted_by_date(self):
        self.make_log(1, repetitions=5, weight=100)
        self.make_log(3, repetitions=10, weight=60)

        self.user_login('test')
        rows = self.rows(self.client.get(self.url))[1:]
        dates = [row[0] for row in rows]

        self.assertEqual(dates, sorted(dates))

    def test_date_range(self):
        self.make_log(1, repetitions=5, weight=100)
        self.make_log(30, repetitions=10, weight=60)
        start = (timezone.localdate() - datetime.timedelta(days=7)).isoformat()

        self.user_login('test')
        rows = self.rows(self.client.get(self.url, {'start': start}))

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][6], '100.00')

    def test_end_date(self):
        self.user_login('test')
        rows = self.rows(self.client.get(self.url, {'end': '2025-10-31'}))

        # The fixture log is from 2025-11-01, so nothing is left
        self.assertEqual(len(rows), 1)

    def test_invalid_dates_are_ignored(self):
        self.user_login('test')
        rows = self.rows(self.client.get(self.url, {'start': 'yesterday', 'end': '2025-13-45'}))
        self.assertEqual(len(rows), 2)

    def test_optional_values_and_notes(self):
        self.make_log(0, repetitions=3, weight=None, rir=Decimal('1.5'), rest=90, notes='=cmd')

        self.user_login('test')
        last = self.rows(self.client.get(self.url))[-1]

        self.assertEqual(last[6], '')  # no weight
        self.assertEqual(last[8], '1.5')
        self.assertEqual(last[9], '90')
        self.assertEqual(last[10], "'=cmd")
