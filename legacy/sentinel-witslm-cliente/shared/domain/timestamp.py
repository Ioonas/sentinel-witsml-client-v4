import datetime
from typing import Tuple, List

try:
    import zoneinfo
except ImportError:
    from backports import zoneinfo  # type: ignore

DRILLING_TIMEZONES: List[Tuple[str, str]] = [
    ("UTC", "UTC (Telemetría nativa en UTC)"),
    ("America/Mexico_City", "America/Mexico_City (UTC -06:00 - CDMX, Tabasco, Veracruz, Campeche)"),
    ("America/Monterrey", "America/Monterrey (UTC -06:00)"),
    ("America/Cancun", "America/Cancun (UTC -05:00)"),
    ("America/Tijuana", "America/Tijuana (UTC -08:00 / -07:00)"),
    ("America/Bogota", "America/Bogota (UTC -05:00)"),
    ("America/Caracas", "America/Caracas (UTC -04:00)"),
    ("America/Chicago", "America/Chicago / America/Houston (UTC -06:00 / -05:00)")
]


class TimestampSanitizer:
    """Conversor y normalizador puro de marcas temporales de perforación hacia ISO 8601 UTC."""

    @staticmethod
    def get_zoneinfo(tz_name: str) -> datetime.tzinfo:
        try:
            return zoneinfo.ZoneInfo(tz_name)
        except Exception:
            return datetime.timezone.utc

    @classmethod
    def sanitize(cls, val_str: str, source_tz_str: str = "America/Mexico_City") -> Tuple[datetime.datetime, str, bool]:
        tz = cls.get_zoneinfo(source_tz_str)
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        now_local = datetime.datetime.now(tz)

        val_clean = str(val_str).strip()
        if not val_clean:
            return now_utc, now_utc.strftime("%Y-%m-%dT%H:%M:%S.000Z"), True

        try:
            num_val = float(val_clean)
            if num_val > 946684800:  # Epoch Unix a partir de año 2000
                if num_val > 1e11:
                    num_val /= 1000.0
                dt_obj = datetime.datetime.fromtimestamp(num_val, tz=datetime.timezone.utc)
                return dt_obj, dt_obj.strftime("%Y-%m-%dT%H:%M:%S.000Z"), False

            elif 0 <= num_val <= 86400:  # Segundos transcurridos en el día local
                hours = int(num_val // 3600)
                minutes = int((num_val % 3600) // 60)
                seconds = int(num_val % 60)
                microseconds = int((num_val - int(num_val)) * 1e6)

                local_dt = now_local.replace(
                    hour=hours, minute=minutes, second=seconds, microsecond=microseconds
                )
                utc_dt = local_dt.astimezone(datetime.timezone.utc)
                return utc_dt, utc_dt.strftime("%Y-%m-%dT%H:%M:%S.000Z"), False
        except ValueError:
            pass

        try:
            time_parts = [int(p) for p in val_clean.split(":")[:3]]
            if len(time_parts) in (2, 3):
                h = time_parts[0]
                m = time_parts[1]
                s = time_parts[2] if len(time_parts) == 3 else 0
                local_dt = now_local.replace(hour=h, minute=m, second=s, microsecond=0)
                utc_dt = local_dt.astimezone(datetime.timezone.utc)
                return utc_dt, utc_dt.strftime("%Y-%m-%dT%H:%M:%S.000Z"), False
        except Exception:
            pass

        return now_utc, now_utc.strftime("%Y-%m-%dT%H:%M:%S.000Z"), True