"""Provision the two basic templates for one explicitly selected commerce."""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from loyalty.models import Business, Mission


class Command(BaseCommand):
    help = "Enable basic visit and purchase missions for one commerce using explicit goals."

    def add_arguments(self, parser):
        parser.add_argument('business_slug')
        parser.add_argument('--visit-goal', required=True, type=int)
        parser.add_argument('--purchase-goal', required=True, type=int)

    @transaction.atomic
    def handle(self, *args, **options):
        templates = (
            ('confirmed_visits', 'Visitas confirmadas', options['visit_goal']),
            ('confirmed_purchases', 'Compras confirmadas', options['purchase_goal']),
        )
        if any(not 1 <= goal <= 2147483647 for _, _, goal in templates):
            raise CommandError('Cada meta debe ser mayor que cero y caber en un entero de 32 bits.')
        try:
            business = Business.objects.select_for_update().get(slug=options['business_slug'])
        except Business.DoesNotExist as exc:
            raise CommandError('No encontramos el comercio indicado.') from exc
        for template, name, goal in templates:
            mission, created = Mission.objects.get_or_create(
                business=business, mission_scope='basic_mvp', template_code=template, active=True,
                defaults={'name': name, 'category': 'frequency', 'goal': goal},
            )
            if not created and mission.goal != goal:
                raise CommandError('Una plantilla activa ya tiene otra meta. Se conserva la configuraci?n existente.')
        self.stdout.write(self.style.SUCCESS('Plantillas b?sicas activas.'))
