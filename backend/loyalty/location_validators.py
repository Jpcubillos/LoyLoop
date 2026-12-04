"""Canonical validators for merchant public settings, categories, hours, coordinates, and images (LL-129)."""
import ipaddress
import math
import os
import re
import unicodedata
from urllib.parse import quote_plus, urlsplit
from zoneinfo import available_timezones

from .domain_services import invalid


BUSINESS_CATEGORIES = (
    'Cafetería',
    'Restaurante',
    'Barbería',
    'Heladería',
    'Lavado de autos',
    'Gimnasio',
    'Panadería',
    'Tienda',
    'Salud y bienestar',
    'Otros',
)

WEEKDAYS = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')
TIME_RE = re.compile(r'^(?:[01]\d|2[0-3]):[0-5]\d$')
MAX_IMAGE_BYTES = 2 * 1024 * 1024
ALLOWED_IMAGE_MIMES = {'image/png', 'image/jpeg', 'image/webp'}


def _fold(text):
    return ''.join(
        ch for ch in unicodedata.normalize('NFKD', text.strip().lower())
        if not unicodedata.combining(ch)
    )


_CATEGORY_MAP = {_fold(item): item for item in BUSINESS_CATEGORIES}
_CATEGORY_MAP.update({
    'cafes': 'Cafetería',
    'restaurantes': 'Restaurante',
    'belleza': 'Barbería',
    'postres': 'Heladería',
})


def normalize_category(value):
    if not isinstance(value, str) or not value.strip():
        invalid('La categoria es obligatoria.')
    canonical = _CATEGORY_MAP.get(_fold(value))
    if not canonical:
        invalid('Selecciona una categoria valida del catalogo.')
    return canonical


def validate_timezone(value):
    if not isinstance(value, str) or not value.strip():
        invalid('La zona horaria es obligatoria.')
    tz = value.strip()
    if tz not in available_timezones():
        invalid('Zona horaria IANA no valida.')
    return tz


def validate_coordinates(latitude, longitude):
    if latitude is None and longitude is None:
        return None, None
    if latitude is None or longitude is None:
        invalid('Debes indicar tanto la latitud como la longitud.')
    if isinstance(latitude, bool) or isinstance(longitude, bool):
        invalid('Coordenadas geograficas no validas.')
    try:
        lat = float(latitude)
        lon = float(longitude)
    except (TypeError, ValueError):
        invalid('Coordenadas geograficas no validas.')
    if not (math.isfinite(lat) and math.isfinite(lon)):
        invalid('Coordenadas geograficas no finitas.')
    if not (-90.0 <= lat <= 90.0):
        invalid('La latitud debe estar entre -90 y 90.')
    if not (-180.0 <= lon <= 180.0):
        invalid('La longitud debe estar entre -180 y 180.')
    return lat, lon


def _to_minutes(hhmm):
    hours, mins = hhmm.split(':')
    return int(hours) * 60 + int(mins)


def validate_opening_hours(hours):
    if hours is None or hours == {}:
        return {}
    if not isinstance(hours, dict):
        invalid('Los horarios deben ser un objeto por dia de la semana.')
    unknown_days = set(hours.keys()) - set(WEEKDAYS)
    if unknown_days:
        invalid('Los horarios contienen dias no admitidos.')

    normalized = {}
    for day in WEEKDAYS:
        if day not in hours:
            continue
        entry = hours[day]
        if not isinstance(entry, dict):
            invalid(f'Formato de horario no valido para {day}.')
        closed = bool(entry.get('closed', False))
        if closed:
            normalized[day] = {'closed': True, 'ranges': []}
            continue

        ranges = entry.get('ranges')
        if ranges is None and ('open' in entry or 'close' in entry):
            ranges = [{'open': entry.get('open'), 'close': entry.get('close')}]
        if not isinstance(ranges, list) or not ranges or len(ranges) > 4:
            invalid(f'Indica al menos una franja horaria valida para {day}.')

        parsed_ranges = []
        for item in ranges:
            if not isinstance(item, dict):
                invalid(f'Franja horaria invalida para {day}.')
            start = item.get('open')
            end = item.get('close')
            if not isinstance(start, str) or not isinstance(end, str) or not TIME_RE.match(start) or not TIME_RE.match(end):
                invalid(f'Usa formato HH:MM de 24 horas en {day}.')
            start_min = _to_minutes(start)
            end_min = _to_minutes(end)
            if start_min >= end_min:
                invalid(f'La hora de apertura debe ser anterior a la de cierre en {day}.')
            parsed_ranges.append((start_min, end_min, start, end))

        parsed_ranges.sort(key=lambda r: (r[0], r[1]))
        for idx in range(1, len(parsed_ranges)):
            prev = parsed_ranges[idx - 1]
            curr = parsed_ranges[idx]
            if curr[0] < prev[1]:
                invalid(f'Hay horarios solapados o duplicados en {day}.')

        normalized[day] = {
            'closed': False,
            'ranges': [{'open': r[2], 'close': r[3]} for r in parsed_ranges],
        }
    return normalized


def validate_logo_url(url):
    if url is None:
        return None
    if not isinstance(url, str):
        invalid('URL de imagen no valida.')
    cleaned = url.strip()
    if not cleaned:
        return None
    if len(cleaned) > 500:
        invalid('La URL de la imagen es demasiado larga.')
    lowered = cleaned.lower()
    if lowered.endswith('.svg') or '.svg?' in lowered or lowered.endswith('.html') or lowered.startswith(('javascript:', 'data:', 'file:')):
        invalid('Formato o esquema de imagen no permitido.')
    if cleaned.startswith('/assets/'):
        return cleaned
    parsed = urlsplit(cleaned)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
        invalid('La imagen debe servirse por HTTPS valido.')
    try:
        ip = ipaddress.ip_address(parsed.hostname)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            invalid('Destino de imagen no permitido.')
    except ValueError:
        if parsed.hostname in {'localhost', '127.0.0.1'} or parsed.hostname.endswith('.local'):
            invalid('Destino de imagen no permitido.')
    auth_url = os.environ.get('SUPABASE_AUTH_URL', '').strip()
    if auth_url:
        expected_host = urlsplit(auth_url).hostname
        if expected_host and parsed.hostname != expected_host:
            invalid('La imagen debe alojarse en el Storage autorizado del proyecto.')
        if not parsed.path.startswith('/storage/v1/object/public/'):
            invalid('Ruta de Storage no permitida.')
    return cleaned


def validate_image_upload(*, filename, content_type, data_bytes):
    if not isinstance(content_type, str) or content_type.split(';')[0].strip().lower() not in ALLOWED_IMAGE_MIMES:
        invalid('Solo se admiten imagenes PNG, JPEG o WebP.')
    if not isinstance(data_bytes, (bytes, bytearray)) or len(data_bytes) == 0:
        invalid('El archivo de imagen esta vacio.')
    if len(data_bytes) > MAX_IMAGE_BYTES:
        invalid('La imagen supera el limite maximo de 2 MB.')
    if not isinstance(filename, str) or filename.lower().endswith('.svg') or filename.lower().endswith('.html'):
        invalid('Nombre o extension de archivo no permitida.')

    mime = content_type.split(';')[0].strip().lower()
    raw = bytes(data_bytes)
    if mime == 'image/png' and not raw.startswith(b'\x89PNG\r\n\x1a\n'):
        invalid('El contenido no corresponde a una imagen PNG valida.')
    if mime == 'image/jpeg' and not raw.startswith(b'\xff\xd8\xff'):
        invalid('El contenido no corresponde a una imagen JPEG valida.')
    if mime == 'image/webp' and not (raw.startswith(b'RIFF') and raw[8:12] == b'WEBP'):
        invalid('El contenido no corresponde a una imagen WebP valida.')

    safe_name = re.sub(r'[^A-Za-z0-9._-]', '-', os.path.basename(filename).strip())[:80] or 'logo.png'
    return {'filename': safe_name, 'contentType': mime, 'sizeBytes': len(raw)}


def build_maps_url(*, address=None, city=None, latitude=None, longitude=None):
    if latitude is not None and longitude is not None:
        return f'https://www.google.com/maps/search/?api=1&query={latitude},{longitude}'
    parts = [p.strip() for p in (address or '', city or '') if isinstance(p, str) and p.strip()]
    if not parts:
        return None
    return f'https://www.google.com/maps/search/?api=1&query={quote_plus(", ".join(parts))}'
