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

# Django
from django import forms
from django.shortcuts import render
from django.utils.translation import gettext_lazy as _

# wger
from wger.manager.plates import (
    MAX_TARGET,
    PlateCalculatorError,
    calculate_plates,
)


class PlateCalculatorForm(forms.Form):
    target = forms.DecimalField(
        label=_('Target weight (bar included)'),
        min_value=0,
        max_value=MAX_TARGET,
        decimal_places=2,
    )
    unit = forms.ChoiceField(
        label=_('Unit'),
        choices=[('kg', 'kg'), ('lb', 'lb')],
        initial='kg',
    )
    bar = forms.DecimalField(
        label=_('Bar weight'),
        help_text=_('Leave empty for a standard bar (20 kg / 45 lb)'),
        min_value=0,
        max_value=MAX_TARGET,
        decimal_places=2,
        required=False,
    )


def plate_calculator(request):
    """
    Shows which plates to load on each side of the bar for a target weight
    """
    result = None
    error = None

    if 'target' in request.GET:
        form = PlateCalculatorForm(request.GET)
        if form.is_valid():
            try:
                result = calculate_plates(
                    form.cleaned_data['target'],
                    unit=form.cleaned_data['unit'],
                    bar=form.cleaned_data['bar'],
                )
            except PlateCalculatorError as e:
                error = str(e)
    else:
        form = PlateCalculatorForm()

    return render(
        request,
        'plates/calculator.html',
        {'form': form, 'result': result, 'error': error},
    )
