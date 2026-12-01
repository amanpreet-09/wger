# -*- coding: utf-8 -*-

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

# Standard Library
import csv
import datetime
import logging

# Django
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.utils import timezone
from django.utils.translation import gettext as _

# wger
from wger.manager.models import WorkoutLog
from wger.utils.language import load_language


logger = logging.getLogger(__name__)

# Characters that make spreadsheet programs treat a cell as a formula
FORMULA_PREFIXES = ('=', '+', '-', '@', '\t', '\r')


def csv_safe(value):
    """
    Protects a user-written text cell against "CSV injection".

    Excel and LibreOffice run a cell that starts with e.g. "=" as a formula,
    so a note like "=HYPERLINK(...)" would become a live link when the file
    is opened. Prefixing such text with an apostrophe makes it plain text.
    """
    if isinstance(value, str) and value.startswith(FORMULA_PREFIXES):
        return f"'{value}"
    return value


def _parse_date(value: str | None) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat(value) if value else None
    except ValueError:
        return None


@login_required
def export_logs_csv(request):
    """
    Exports all logged sets of the current user as a CSV file, one set per row.

    The optional query parameters ``start`` and ``end`` (YYYY-MM-DD, both
    inclusive) limit the export to a date range.
    """
    logs = (
        WorkoutLog.objects.filter(user=request.user)
        .select_related('exercise', 'routine', 'repetitions_unit', 'weight_unit')
        .order_by('date', 'id')
    )

    start = _parse_date(request.GET.get('start'))
    end = _parse_date(request.GET.get('end'))
    if start:
        logs = logs.filter(date__date__gte=start)
    if end:
        logs = logs.filter(date__date__lte=end)

    language = load_language().short_name

    # Look up every exercise name only once, not once per logged set
    exercise_names: dict[int, str] = {}

    def exercise_name(log: WorkoutLog) -> str:
        if log.exercise_id not in exercise_names:
            translation = log.exercise.get_translation(language)
            exercise_names[log.exercise_id] = translation.name if translation else ''
        return exercise_names[log.exercise_id]

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    filename = f'workout-log-{datetime.date.today().isoformat()}.csv'
    response['Content-Disposition'] = f'attachment; filename={filename}'

    writer = csv.writer(response)
    writer.writerow(
        [
            _('Date'),
            _('Time'),
            _('Exercise'),
            _('Routine'),
            _('Repetitions'),
            _('Unit'),
            _('Weight'),
            _('Unit'),
            _('RiR'),
            _('Rest (seconds)'),
            _('Notes'),
        ]
    )

    for log in logs:
        local = timezone.localtime(log.date) if timezone.is_aware(log.date) else log.date
        writer.writerow(
            [
                local.date().isoformat(),
                local.strftime('%H:%M'),
                csv_safe(exercise_name(log)),
                csv_safe(log.routine.name) if log.routine else '',
                log.repetitions if log.repetitions is not None else '',
                log.repetitions_unit.name if log.repetitions_unit else '',
                log.weight if log.weight is not None else '',
                log.weight_unit.name if log.weight_unit else '',
                log.rir if log.rir is not None else '',
                log.rest if log.rest is not None else '',
                csv_safe(log.notes or ''),
            ]
        )

    return response
