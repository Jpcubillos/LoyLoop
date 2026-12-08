from time import sleep, time

from django.core.management.base import BaseCommand
from django.db import close_old_connections, connection
from django.utils import timezone

from loyalty.expo_push import is_configured
from loyalty.models import PushDelivery
from loyalty.push_services import EXPIRATION, step


class Command(BaseCommand):
    help = 'Deliver consented transaction notices and expire temporary operational rows.'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true')

    def handle(self, *args, **options):
        while True:
            close_old_connections()
            with connection.cursor() as cursor:
                cursor.execute('DELETE FROM public.api_rate_windows WHERE expires_at < %s', [int(time())])
            PushDelivery.objects.filter(created_at__lt=timezone.now() - EXPIRATION).delete()
            if is_configured():
                for _ in range(100):
                    if not step():
                        break
            if options['once']:
                return
            sleep(15)
