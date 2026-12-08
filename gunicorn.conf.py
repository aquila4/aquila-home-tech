"""Download a local, attributed GeoIP database before Railway workers start."""
import os
import logging
from pathlib import Path
from datetime import datetime, timezone, timedelta
from urllib.request import urlopen
import gzip
import tempfile
import time
import shutil

def on_starting(server):
    if not os.environ.get("RAILWAY_SERVICE_ID") or os.environ.get("ANALYTICS_GEOIP_DB"):
        return
    from geoip2.database import Reader
    base = Path(tempfile.gettempdir()) / "aquila-geoip"
    base.mkdir(mode=0o700, exist_ok=True)
    destination = base / "city.mmdb"
    temp = base / "city.tmp"
    os.environ["ANALYTICS_GEOIP_DB"] = str(destination)
    os.environ.setdefault("ANALYTICS_TRUST_RAILWAY_PROXY", "1")
    now = datetime.now(timezone.utc)
    months = [now.strftime("%Y-%m"), (now.replace(day=1)-timedelta(days=1)).strftime("%Y-%m")]
    deadline = time.monotonic()+55
    for month in months:
        try:
            url = f"https://download.db-ip.com/free/dbip-city-lite-{month}.mmdb.gz"
            with urlopen(url, timeout=10) as response, gzip.GzipFile(fileobj=response) as source, temp.open("wb") as out:
                total = 0
                while True:
                    if time.monotonic() > deadline:
                        raise TimeoutError("GeoIP download deadline")
                    chunk = source.read(1024*1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > 250*1024*1024:
                        raise ValueError("GeoIP database exceeds size limit")
                    out.write(chunk)
            with Reader(str(temp)) as reader:
                reader.metadata()
            temp.replace(destination)
            server.log.info("DB-IP City Lite database loaded: %s", month)
            return
        except Exception as exc:
            temp.unlink(missing_ok=True)
            server.log.warning("GeoIP database unavailable for %s: %s", month, type(exc).__name__)
            if time.monotonic() >= deadline:
                break
    server.log.warning("Analytics will continue without geographic data.")
