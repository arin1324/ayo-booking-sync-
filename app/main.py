"""Titik masuk ASGI: ``uvicorn app.main:app``.

Konfigurasi dimuat dari environment (systemd ``EnvironmentFile``). Aplikasi
gagal start bila konfigurasi tidak valid (mis. ``AYO_API_KEY`` kosong).

Mode aktif (SANDBOX/PRODUCTION) selalu dicetak saat start agar tidak pernah
tertukar tanpa sadar (log penanda wajib).
"""

from __future__ import annotations

import logging

from .api import create_app
from .config import (
    avm_banner,
    calendar_banner,
    load_config,
    mode_banner,
    openapi_banner,
    payment_banner,
)

# Layanan systemd memakai environment nyata (/etc/ayo-sync/env), bukan .env.
_config = load_config()

logging.basicConfig(
    level=getattr(logging, _config.log_level, logging.INFO),
    format="%(levelname)s %(name)s %(message)s",
)

_log = logging.getLogger("ayo.main")
_log.info("%s", mode_banner(_config))
_log.info("%s", calendar_banner(_config))
_log.info("%s", openapi_banner(_config))
_log.info("%s", avm_banner(_config))
_log.info("%s", payment_banner(_config))

app = create_app(_config)
