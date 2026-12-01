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

# Third Party
from drf_spectacular.utils import extend_schema
from rest_framework import (
    serializers,
    status,
)
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

# wger
from wger.manager.plates import (
    MAX_TARGET,
    PlateCalculatorError,
    calculate_plates,
)


class PlateCalculatorQuerySerializer(serializers.Serializer):
    target = serializers.DecimalField(
        max_digits=7, decimal_places=2, min_value=0, max_value=MAX_TARGET
    )
    unit = serializers.ChoiceField(choices=['kg', 'lb'], default='kg')
    bar = serializers.DecimalField(
        max_digits=7,
        decimal_places=2,
        min_value=0,
        max_value=MAX_TARGET,
        required=False,
        help_text='Weight of the bar, default 20 kg / 45 lb',
    )
    plates = serializers.CharField(
        required=False,
        help_text='Comma-separated plate sizes available, e.g. "20,10,5,2.5"',
    )

    def validate_plates(self, value):
        # The numbers themselves are checked by calculate_plates
        return [p.strip() for p in value.split(',') if p.strip()]


class GroupedPlateSerializer(serializers.Serializer):
    plate = serializers.CharField()
    count = serializers.IntegerField()


class PlateCalculatorResponseSerializer(serializers.Serializer):
    unit = serializers.CharField()
    target = serializers.CharField()
    bar = serializers.CharField()
    achieved = serializers.CharField(help_text='Total weight on the bar, bar included')
    remainder = serializers.CharField(help_text='How much is missing to reach the target')
    exact = serializers.BooleanField()
    plates_per_side = serializers.ListField(child=serializers.CharField())
    grouped = GroupedPlateSerializer(many=True)


class PlateCalculatorView(APIView):
    """
    Calculates which plates to load on each side of a barbell
    """

    permission_classes = (AllowAny,)

    @extend_schema(
        parameters=[PlateCalculatorQuerySerializer],
        responses={200: PlateCalculatorResponseSerializer},
    )
    def get(self, request):
        query = PlateCalculatorQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = query.validated_data

        try:
            result = calculate_plates(
                data['target'],
                unit=data['unit'],
                bar=data.get('bar'),
                plates=data.get('plates'),
            )
        except PlateCalculatorError as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(result.to_dict())
