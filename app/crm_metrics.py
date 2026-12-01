"""Perhitungan metrik CRM dari SQLite (kontrak ``crm-6``).

Seluruh fungsi di modul ini membaca data lokal dan tidak melakukan I/O
jaringan. Definisi mengikuti ``docs/API_CRM.md``:

- kunjungan = blok waktu bersambung pada tanggal yang sama;
- hanya booking yang sudah terjadi dan tidak batal yang dihitung;
- durasi adalah durasi terjadwal, bukan durasi aktual;
- harga ``0``/``1`` adalah placeholder dan tidak masuk nilai transaksi.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta
from difflib import SequenceMatcher
from math import ceil, floor
from statistics import median
from typing import Any, Iterable, Sequence

from . import clock
from .availability import minutes_to_hhmm, parse_hhmm
from .config import Config

DEFINITIONS_VERSION = "crm-6"
MAX_PERIOD_DAYS = 366

PERIOD_LABELS: tuple[tuple[str, str], ...] = (
    ("7d", "7 hari terakhir"),
    ("30d", "30 hari terakhir"),
    ("this_month", "Bulan ini"),
    ("last_month", "Bulan sebelumnya"),
    ("90d", "3 bulan terakhir"),
    ("custom", "Rentang tanggal sendiri"),
)

STATUS_LABELS = {
    "new": "Pelanggan Baru",
    "active": "Pelanggan Aktif",
    "declining": "Mulai Jarang Bermain",
    "inactive": "Tidak Aktif",
    "dormant": "Pasif",
}
STATUS_ORDER = ("new", "active", "declining", "inactive", "dormant")

SEGMENT_DEFS: tuple[tuple[str, str], ...] = (
    ("new", "Pelanggan Baru"),
    ("regular", "Pelanggan Rutin"),
    ("high_value", "Bernilai Tinggi"),
    ("often", "Sering Bermain"),
    ("long_session", "Sesi Bermain Panjang"),
    ("declining", "Mulai Jarang Bermain"),
    ("inactive", "Tidak Aktif"),
    ("coaching", "Pelanggan Coaching"),
)
SEGMENT_LABELS = dict(SEGMENT_DEFS)

FOLLOW_UP_DEFS: tuple[tuple[str, str], ...] = (
    ("frequency_declined", "Frekuensi bermain menurun"),
    ("play_minutes_declined", "Total jam bermain menurun"),
    ("session_shorter", "Durasi sesi memendek"),
    ("new_not_returned", "Pelanggan baru belum kembali"),
    ("inactive", "Sudah lama tidak bermain"),
    ("high_value_declining", "Pelanggan bernilai tinggi menurun"),
)
FOLLOW_UP_LABELS = dict(FOLLOW_UP_DEFS)

FOLLOW_UP_STATUS_DEFS: tuple[tuple[str, str], ...] = (
    ("not_contacted", "Belum dihubungi"),
    ("contacted", "Sudah dihubungi"),
    ("responded", "Merespons"),
    ("interested", "Berminat kembali"),
    ("booked", "Sudah booking"),
    ("not_interested", "Tidak berminat"),
    ("follow_up_later", "Perlu dihubungi kembali"),
)

HABIT_LABELS = {
    "often_long": "Sering datang, sesi panjang",
    "often_short": "Sering datang, sesi singkat",
    "rare_long": "Jarang datang, sesi panjang",
    "rare_short": "Jarang datang, sesi singkat",
}

HABIT_NOTES = {
    "often_long": "Sering datang dengan durasi sesi yang relatif panjang.",
    "often_short": "Sering datang dengan durasi sesi yang relatif singkat.",
    "rare_long": "Jarang datang, tetapi memilih sesi yang relatif panjang.",
    "rare_short": "Jarang datang dengan durasi sesi yang relatif singkat.",
}


class PeriodError(ValueError):
    """Parameter periode/tanggal tidak valid; dipetakan endpoint ke HTTP 422."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


# --------------------------------------------------------------------------
# Periode dan tanggal
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Period:
    key: str
    start: date
    end: date
    compare_start: date
    compare_end: date
    clamped: bool = False

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    @property
    def compare_days(self) -> int:
        return (self.compare_end - self.compare_start).days + 1


def _parse_iso(value: str | None, field_name: str) -> date:
    if not value:
        raise PeriodError(
            "invalid_parameter",
            f"Parameter '{field_name}' wajib diisi dengan tanggal YYYY-MM-DD.",
        )
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        raise PeriodError(
            "invalid_parameter",
            f"Parameter '{field_name}' harus tanggal YYYY-MM-DD.",
        ) from None


def parse_period(
    key: str | None,
    from_raw: str | None,
    to_raw: str | None,
    today: date,
) -> Period:
    """Hitung rentang analisis dan pembandingnya (docs/API_CRM.md §4.6)."""
    chosen = (key or "30d").strip().lower()
    if chosen not in {name for name, _ in PERIOD_LABELS}:
        raise PeriodError(
            "invalid_period", "Parameter 'period' tidak dikenal."
        )

    clamped = False
    if chosen == "custom":
        if not from_raw or not to_raw:
            raise PeriodError(
                "invalid_period",
                "Periode 'custom' wajib menyertakan 'from' dan 'to'.",
            )
        start = _parse_iso(from_raw, "from")
        end = _parse_iso(to_raw, "to")
        if start > end:
            raise PeriodError(
                "invalid_period", "Parameter 'from' harus sebelum atau sama dengan 'to'."
            )
        if (end - start).days + 1 > MAX_PERIOD_DAYS:
            raise PeriodError(
                "invalid_period", f"Rentang tanggal maksimal {MAX_PERIOD_DAYS} hari."
            )
        if end > today:
            end = today
            clamped = True
        if start > end:
            raise PeriodError(
                "invalid_period", "Rentang tanggal seluruhnya berada di masa depan."
            )
        days = (end - start).days + 1
        compare_end = start - timedelta(days=1)
        compare_start = compare_end - timedelta(days=days - 1)
    elif chosen == "7d":
        start, end = today - timedelta(days=6), today
        compare_end = start - timedelta(days=1)
        compare_start = compare_end - timedelta(days=6)
    elif chosen == "90d":
        start, end = today - timedelta(days=89), today
        compare_end = start - timedelta(days=1)
        compare_start = compare_end - timedelta(days=89)
    elif chosen == "this_month":
        start, end = today.replace(day=1), today
        compare_end = start - timedelta(days=1)
        compare_start = compare_end.replace(day=1)
    elif chosen == "last_month":
        compare_end = today.replace(day=1) - timedelta(days=1)
        start = compare_end.replace(day=1)
        end = compare_end
        previous_end = start - timedelta(days=1)
        compare_start = previous_end.replace(day=1)
        compare_end = previous_end
    else:  # 30d
        start, end = today - timedelta(days=29), today
        compare_end = start - timedelta(days=1)
        compare_start = compare_end - timedelta(days=29)

    return Period(
        key=chosen,
        start=start,
        end=end,
        compare_start=compare_start,
        compare_end=compare_end,
        clamped=clamped,
    )


def add_months(value: date, months: int) -> date:
    total = value.year * 12 + value.month - 1 + months
    return date(total // 12, total % 12 + 1, 1)


def month_bounds(month: date) -> tuple[date, date]:
    first = month.replace(day=1)
    return first, add_months(first, 1) - timedelta(days=1)


def _pct(part: int, whole: int) -> float | None:
    if whole <= 0:
        return None
    return round(part / whole * 100, 1)


def _change(current: int, previous: int) -> float | None:
    if previous == 0:
        return None if current == 0 else 100.0
    return round((current - previous) / previous * 100, 1)


def percentile(values: Sequence[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    position = (len(ordered) - 1) * pct / 100
    lower = floor(position)
    upper = ceil(position)
    if lower == upper:
        return float(ordered[lower])
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


# --------------------------------------------------------------------------
# Data mentah
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Slot:
    source: str
    booking_id: int
    day: str
    day_obj: date
    start: int
    end: int
    field_id: int
    field_name: str
    session_duration: int
    status: str
    price: int
    payment_method: str
    payment_rule: str
    addons: tuple[str, ...]
    created_at: str
    active: bool
    price_known: bool = False

    @property
    def duration(self) -> int:
        return max(0, self.end - self.start)


@dataclass
class VisitBlock:
    day: str
    day_obj: date
    start: int
    end: int
    slots: list[Slot]
    counts_as_visit: bool = True

    @property
    def play_minutes(self) -> int:
        return max(0, self.end - self.start)

    @property
    def court_minutes(self) -> int:
        return sum(slot.session_duration for slot in self.slots)

    @property
    def play_minutes_with_known_price(self) -> int:
        return sum(
            slot.duration for slot in self.slots if slot.price_known
        )

    @property
    def revenue_total(self) -> int:
        return sum(slot.price for slot in self.slots if slot.price_known)


def group_slots(
    slots: Iterable[Slot], *, counts_as_visit: bool = True
) -> list[VisitBlock]:
    """Gabungkan slot bersambung pada tanggal yang sama menjadi kunjungan."""
    by_day: dict[str, list[Slot]] = {}
    for slot in slots:
        by_day.setdefault(slot.day, []).append(slot)

    blocks: list[VisitBlock] = []
    for day in sorted(by_day):
        items = sorted(
            by_day[day],
            key=lambda s: (s.start, s.end, s.source, s.booking_id),
        )
        current: list[Slot] = [items[0]]
        current_end = items[0].end
        for slot in items[1:]:
            if slot.start <= current_end:
                current.append(slot)
                current_end = max(current_end, slot.end)
            else:
                blocks.append(_make_block(current, counts_as_visit))
                current = [slot]
                current_end = slot.end
        blocks.append(_make_block(current, counts_as_visit))

    blocks.sort(key=lambda b: (b.day, b.start))
    return blocks


def _make_block(slots: list[Slot], counts_as_visit: bool) -> VisitBlock:
    ordered = sorted(slots, key=lambda s: (s.start, s.end, s.source, s.booking_id))
    return VisitBlock(
        day=ordered[0].day,
        day_obj=ordered[0].day_obj,
        start=ordered[0].start,
        end=max(slot.end for slot in ordered),
        slots=ordered,
        counts_as_visit=counts_as_visit,
    )


@dataclass
class Customer:
    key: str
    customer_id: int
    identity: str
    name: str
    first_name: str = ""
    username: str = ""
    phone: str = ""
    email: str = ""
    deleted: bool = False
    lifetime_success: int | None = None
    lifetime_cancelled: int | None = None
    lifetime_latest: str | None = None
    slots: list[Slot] = field(default_factory=list)
    _name_ts: str = ""
    # Ringkasan seluruh riwayat (dihitung sekali saat data dimuat).
    first_visit: str | None = None
    last_visit: str | None = None
    total_visits: int = 0
    visit_dates: tuple[str, ...] = ()


@dataclass
class ActivityMetrics:
    blocks: list[VisitBlock] = field(default_factory=list)
    cancelled_slots: int = 0

    @property
    def visits(self) -> int:
        return len(self.blocks)

    @property
    def slots(self) -> int:
        return sum(len(block.slots) for block in self.blocks)

    @property
    def play_minutes(self) -> int:
        return sum(block.play_minutes for block in self.blocks)

    @property
    def court_minutes(self) -> int:
        return sum(block.court_minutes for block in self.blocks)

    @property
    def avg_session_minutes(self) -> int:
        return round(self.play_minutes / self.visits) if self.visits else 0

    @property
    def last_visit_date(self) -> str | None:
        return self.blocks[-1].day if self.blocks else None

    @property
    def visit_dates(self) -> list[str]:
        return sorted({block.day for block in self.blocks})

    @property
    def revenue_total(self) -> int:
        return sum(block.revenue_total for block in self.blocks)

    @property
    def known_price_slots(self) -> int:
        return sum(
            1
            for block in self.blocks
            for slot in block.slots
            if slot.price_known
        )

    @property
    def revenue_slots(self) -> int:
        return self.slots

    @property
    def visits_with_known_price(self) -> int:
        return sum(
            1
            for block in self.blocks
            if any(slot.price_known for slot in block.slots)
        )

    @property
    def revenue_complete(self) -> bool:
        return self.known_price_slots == self.slots


def normalize_guest_name(name: str) -> str:
    """Rapikan nama tamu: huruf kecil, tanpa tanda baca, spasi tunggal."""
    cleaned = re.sub(r"[^0-9a-z]+", " ", (name or "").lower())
    return " ".join(cleaned.split())


def guest_key(name: str) -> str:
    normalized = normalize_guest_name(name)
    if not normalized:
        return ""
    return "g:" + normalized.replace(" ", "-")


def wa_link(phone: str | None) -> str | None:
    digits = re.sub(r"\D", "", phone or "")
    if not digits:
        return None
    if digits.startswith("0"):
        digits = "62" + digits[1:]
    elif digits.startswith("8"):
        digits = "62" + digits
    if len(digits) < 10:
        return None
    return f"https://wa.me/{digits}"


def _addons(value: str | None) -> tuple[str, ...]:
    if not value:
        return ()
    return tuple(part.strip() for part in value.split(",") if part.strip())


# --------------------------------------------------------------------------
# Dataset
# --------------------------------------------------------------------------


class CrmDataset:
    """Data booking + profil pelanggan yang sudah dinormalisasi."""

    def __init__(self, conn: sqlite3.Connection, cfg: Config) -> None:
        self.tenant_id = cfg.tenant_id
        self.free_statuses = {status.upper() for status in cfg.free_statuses}
        self.expose_contact = cfg.expose_customer_contact
        self.price_known_min = cfg.crm_price_known_min
        self.today = clock.venue_today()
        self.customers: dict[str, Customer] = {}
        self._profile_only: list[tuple[int, sqlite3.Row]] = []
        self.history_start: date | None = None
        # Pemetaan alias tamu (alias_key -> canonical_key) dan nama tampil.
        self.aliases: dict[str, str] = {}
        self.alias_names: dict[str, str] = {}
        self._load(conn)
        self._finish()

    # --- pemuatan --------------------------------------------------------
    def _load(self, conn: sqlite3.Connection) -> None:
        rows = conn.execute(
            """
            SELECT b.source, b.booking_id, b.booking_date, b.field_id,
                   b.start_time, b.end_time, b.customer, b.customer_id,
                   b.status, b.price, b.payment_method, b.payment_rule,
                   b.addons, b.created_at, b.removed_at, b.updated_at,
                   f.name AS field_name, f.session_duration
            FROM bookings b
            LEFT JOIN fields f
              ON f.tenant_id = b.tenant_id AND f.field_id = b.field_id
            WHERE b.tenant_id = ?
            """,
            (self.tenant_id,),
        )

        for row in rows:
            try:
                day_obj = date.fromisoformat(row["booking_date"])
            except (TypeError, ValueError):
                continue
            start = parse_hhmm(row["start_time"])
            end = parse_hhmm(row["end_time"])
            if start is None or end is None or end <= start:
                continue

            status = str(row["status"] or "").upper()
            active = row["removed_at"] is None and status not in self.free_statuses
            customer_id = int(row["customer_id"] or 0)
            if customer_id > 0:
                key = f"c:{customer_id}"
            else:
                key = guest_key(row["customer"])
                if not key:
                    continue

            customer = self.customers.get(key)
            if customer is None:
                customer = Customer(
                    key=key,
                    customer_id=customer_id,
                    identity="account" if customer_id > 0 else "guest",
                    name=str(row["customer"] or "").strip(),
                )
                self.customers[key] = customer

            slot = Slot(
                source=str(row["source"]),
                booking_id=int(row["booking_id"]),
                day=row["booking_date"],
                day_obj=day_obj,
                start=start,
                end=end,
                field_id=int(row["field_id"]),
                field_name=str(row["field_name"] or f"Lapangan {row['field_id']}"),
                session_duration=int(row["session_duration"] or 60),
                status=status,
                price=int(row["price"] or 0),
                payment_method=str(row["payment_method"] or ""),
                payment_rule=str(row["payment_rule"] or ""),
                addons=_addons(row["addons"]),
                created_at=str(row["created_at"] or ""),
                active=active,
                price_known=int(row["price"] or 0) >= self.price_known_min,
            )
            customer.slots.append(slot)

            updated = str(row["updated_at"] or row["created_at"] or "")
            if updated >= customer._name_ts and str(row["customer"] or "").strip():
                customer.name = str(row["customer"]).strip()
                customer._name_ts = updated

            if self.history_start is None or day_obj < self.history_start:
                self.history_start = day_obj

        for row in conn.execute(
            """
            SELECT customer_id, name, first_name, username, email, phone,
                   latest_booking_date, total_booking_success,
                   total_booking_cancelled, is_deleted_account
            FROM customers
            WHERE tenant_id = ? AND removed_at IS NULL
            """,
            (self.tenant_id,),
        ):
            customer_id = int(row["customer_id"])
            if customer_id <= 0:
                continue
            key = f"c:{customer_id}"
            customer = self.customers.get(key)
            if customer is None:
                customer = Customer(
                    key=key,
                    customer_id=customer_id,
                    identity="account",
                    name=str(row["name"] or "").strip(),
                )
                self.customers[key] = customer
            name = str(row["name"] or "").strip()
            if name:
                customer.name = name
            customer.first_name = str(row["first_name"] or "")
            customer.username = str(row["username"] or "")
            customer.email = str(row["email"] or "")
            customer.phone = str(row["phone"] or "")
            customer.deleted = bool(row["is_deleted_account"])
            customer.lifetime_success = int(row["total_booking_success"] or 0)
            customer.lifetime_cancelled = int(row["total_booking_cancelled"] or 0)
            customer.lifetime_latest = row["latest_booking_date"]

        self._load_aliases(conn)

    def _load_aliases(self, conn: sqlite3.Connection) -> None:
        """Gabungkan tamu yang dipetakan lewat ``crm_customer_alias``.

        Alias hanya menyentuh ``Customer.slots`` di memori; baris ``bookings``
        tidak diubah. Nama tampil memakai ``name_override`` bila ada.
        """
        try:
            rows = conn.execute(
                """
                SELECT canonical_key, alias_key, name_override
                FROM crm_customer_alias
                WHERE tenant_id = ?
                """,
                (self.tenant_id,),
            ).fetchall()
        except sqlite3.OperationalError:
            return
        if not rows:
            return
        raw = {row["alias_key"]: row["canonical_key"] for row in rows}

        def resolve(key: str) -> str:
            seen: set[str] = set()
            while key in raw and key not in seen:
                seen.add(key)
                key = raw[key]
            return key

        for row in rows:
            alias_key = str(row["alias_key"])
            canonical_key = resolve(str(row["canonical_key"]))
            if not canonical_key.startswith("g:") or not alias_key.startswith("g:"):
                continue
            if alias_key == canonical_key:
                continue
            alias = self.customers.get(alias_key)
            canonical = self.customers.get(canonical_key)
            if alias is None or canonical is None:
                continue
            if alias.identity != "guest" or canonical.identity != "guest":
                continue
            self.aliases[alias_key] = canonical_key
            canonical.slots.extend(alias.slots)
            self.customers.pop(alias_key, None)
            override = row["name_override"]
            if override:
                self.alias_names[canonical_key] = str(override)
        for canonical_key, display in self.alias_names.items():
            customer = self.customers.get(canonical_key)
            if customer is not None:
                customer.name = display

    def _finish(self) -> None:
        if self.history_start is not None and self.history_start > self.today:
            # Venue baru yang hanya punya booking masa depan: jendela data
            # dimulai hari ini, bukan tanggal masa depan.
            self.history_start = self.today
        for customer in self.customers.values():
            if not customer.name:
                customer.name = (
                    f"Pelanggan #{customer.customer_id}"
                    if customer.identity == "account"
                    else "Tanpa Nama"
                )
            past = [
                slot
                for slot in customer.slots
                if slot.active and slot.day_obj <= self.today
            ]
            blocks = group_slots(past)
            customer.first_visit = blocks[0].day if blocks else None
            customer.last_visit = blocks[-1].day if blocks else None
            customer.total_visits = len(blocks)
            customer.visit_dates = tuple(sorted({block.day for block in blocks}))

    # --- akses -----------------------------------------------------------
    def visible_customers(
        self, *, include_guests: bool = True, include_deleted: bool = False
    ) -> list[Customer]:
        result = []
        for customer in self.customers.values():
            if customer.identity == "guest" and not include_guests:
                continue
            if customer.deleted and not include_deleted:
                continue
            result.append(customer)
        result.sort(key=lambda c: (c.customer_id, c.key))
        return result

    def find_customer(self, key: str) -> Customer | None:
        key = self.aliases.get(key, key)
        customer = self.customers.get(key)
        if customer is not None:
            return customer
        if key.startswith("g:"):
            normalized = normalize_guest_name(key[2:].replace("-", " "))
            if normalized:
                resolved = "g:" + normalized.replace(" ", "-")
                resolved = self.aliases.get(resolved, resolved)
                return self.customers.get(resolved)
        return None

    # --- metrik ----------------------------------------------------------
    def activity(
        self, customer: Customer, start: date, end: date
    ) -> ActivityMetrics:
        active = [
            slot
            for slot in customer.slots
            if slot.active
            and start <= slot.day_obj <= end
            and slot.day_obj <= self.today
        ]
        cancelled = [
            slot
            for slot in customer.slots
            if not slot.active and start <= slot.day_obj <= end
        ]
        return ActivityMetrics(
            blocks=group_slots(active),
            cancelled_slots=len(cancelled),
        )

    def upcoming_blocks(self, customer: Customer) -> list[VisitBlock]:
        future = [
            slot
            for slot in customer.slots
            if slot.active and slot.day_obj > self.today
        ]
        return group_slots(future)

    def revenue_between(self, customer: Customer, start: date, end: date) -> int:
        return sum(
            slot.price
            for slot in customer.slots
            if slot.active
            and slot.price_known
            and start <= slot.day_obj <= end
            and slot.day_obj <= self.today
        )


def avg_gap_days(dates: Iterable[str]) -> float | None:
    ordered = sorted(set(dates))
    if len(ordered) < 2:
        return None
    parsed = [date.fromisoformat(day) for day in ordered]
    gaps = [(b - a).days for a, b in zip(parsed, parsed[1:])]
    return round(sum(gaps) / len(gaps), 1)


def data_window(dataset: CrmDataset, period: Period) -> dict[str, Any]:
    history = dataset.history_start
    if history is None:
        return {
            "history_start_date": dataset.today.isoformat(),
            "today": dataset.today.isoformat(),
            "history_days": 1,
            "partial": False,
        }
    return {
        "history_start_date": history.isoformat(),
        "today": dataset.today.isoformat(),
        "history_days": (dataset.today - history).days + 1,
        "partial": period.start < history,
    }


def period_block(period: Period) -> dict[str, Any]:
    return {
        "key": period.key,
        "from": period.start.isoformat(),
        "to": period.end.isoformat(),
        "days": period.days,
        "clamped": period.clamped,
        "compare": {
            "from": period.compare_start.isoformat(),
            "to": period.compare_end.isoformat(),
            "days": period.compare_days,
        },
    }


# --------------------------------------------------------------------------
# Analisis per periode
# --------------------------------------------------------------------------


@dataclass
class CustomerPeriod:
    customer: Customer
    current: ActivityMetrics
    previous: ActivityMetrics
    status: str
    visits_per_month: float
    segments: tuple[str, ...] = ()
    quadrant: str = "rare_short"

    @property
    def key(self) -> str:
        return self.customer.key

    @property
    def avg_session_minutes(self) -> int:
        return self.current.avg_session_minutes

    @property
    def days_since_last_visit(self) -> int | None:
        if self.customer.last_visit is None:
            return None
        return (self._today - date.fromisoformat(self.customer.last_visit)).days

    _today: date = field(default_factory=lambda: clock.venue_today(), repr=False)


@dataclass
class PeriodAnalysis:
    dataset: CrmDataset
    period: Period
    items: list[CustomerPeriod]
    habit_visit_threshold: float
    habit_duration_threshold: float
    habit_method: str
    high_value_threshold: float | None
    revenue_180: dict[str, int]
    p90_revenue_180: float | None
    cfg: Config

    @property
    def by_key(self) -> dict[str, CustomerPeriod]:
        return {item.key: item for item in self.items}

    @property
    def active_items(self) -> list[CustomerPeriod]:
        return [item for item in self.items if item.current.visits > 0]


def _status_for(
    customer: Customer,
    current: ActivityMetrics,
    previous: ActivityMetrics,
    period: Period,
    today: date,
    inactive_days: int,
    decline_ratio: float,
    decline_min_previous: int,
) -> str:
    if current.visits > 0:
        if customer.first_visit is not None and customer.first_visit >= period.start.isoformat():
            return "new"
        if (
            previous.visits >= decline_min_previous
            and current.visits <= decline_ratio * previous.visits
        ):
            return "declining"
        return "active"
    if customer.last_visit is not None:
        days = (today - date.fromisoformat(customer.last_visit)).days
        if days >= inactive_days:
            return "inactive"
    return "dormant"


def _quadrant(
    visits_per_month: float, avg_session: int, visit_threshold: float, duration_threshold: float
) -> str:
    frequent = visits_per_month >= visit_threshold
    long_session = avg_session >= duration_threshold
    if frequent and long_session:
        return "often_long"
    if frequent:
        return "often_short"
    if long_session:
        return "rare_long"
    return "rare_short"


def analyze(
    dataset: CrmDataset,
    period: Period,
    cfg: Config,
    *,
    include_deleted: bool = False,
) -> PeriodAnalysis:
    today = dataset.today
    items: list[CustomerPeriod] = []
    for customer in dataset.visible_customers(include_deleted=include_deleted):
        current = dataset.activity(customer, period.start, period.end)
        previous = dataset.activity(
            customer, period.compare_start, period.compare_end
        )
        status = _status_for(
            customer,
            current,
            previous,
            period,
            today,
            cfg.crm_inactive_days,
            cfg.crm_decline_ratio,
            cfg.crm_decline_min_previous_visits,
        )
        visits_per_month = (
            round(current.visits * 30 / period.days, 1) if period.days else 0.0
        )
        items.append(
            CustomerPeriod(
                customer=customer,
                current=current,
                previous=previous,
                status=status,
                visits_per_month=visits_per_month,
                _today=today,
            )
        )

    active = [item for item in items if item.current.visits > 0]
    if cfg.crm_habit_method == "config":
        visit_threshold = float(cfg.crm_habit_visit_threshold)
        duration_threshold = float(cfg.crm_habit_duration_threshold)
    elif active:
        visit_threshold = float(
            median([item.visits_per_month for item in active])
        )
        duration_threshold = float(
            median([item.avg_session_minutes for item in active])
        )
    else:
        visit_threshold = float(cfg.crm_habit_visit_threshold)
        duration_threshold = float(cfg.crm_habit_duration_threshold)

    revenue_values = [
        item.current.revenue_total
        for item in items
        if item.current.known_price_slots > 0
    ]
    high_value_threshold = percentile(
        revenue_values, cfg.crm_high_value_percentile
    )

    revenue_180: dict[str, int] = {}
    window_start = today - timedelta(days=179)
    for item in items:
        revenue_180[item.key] = dataset.revenue_between(
            item.customer, window_start, today
        )
    p90_revenue_180 = percentile(
        [value for value in revenue_180.values() if value > 0], 90
    )

    for item in items:
        item.quadrant = _quadrant(
            item.visits_per_month,
            item.avg_session_minutes,
            visit_threshold,
            duration_threshold,
        )
        segments: list[str] = []
        if item.status == "new":
            segments.append("new")
        if item.current.visits >= cfg.crm_regular_min_visits:
            segments.append("regular")
        if (
            high_value_threshold is not None
            and item.current.known_price_slots > 0
            and item.current.revenue_total >= high_value_threshold
        ):
            segments.append("high_value")
        if item.visits_per_month >= visit_threshold:
            segments.append("often")
        if item.avg_session_minutes >= duration_threshold:
            segments.append("long_session")
        if item.status == "declining":
            segments.append("declining")
        if item.status == "inactive":
            segments.append("inactive")
        item.segments = tuple(segments)

    return PeriodAnalysis(
        dataset=dataset,
        period=period,
        items=items,
        habit_visit_threshold=visit_threshold,
        habit_duration_threshold=duration_threshold,
        habit_method=cfg.crm_habit_method,
        high_value_threshold=high_value_threshold,
        revenue_180=revenue_180,
        p90_revenue_180=p90_revenue_180,
        cfg=cfg,
    )


# --------------------------------------------------------------------------
# Tindak lanjut dan prioritas
# --------------------------------------------------------------------------


def follow_up_reasons(
    analysis: PeriodAnalysis, item: CustomerPeriod
) -> list[dict[str, Any]]:
    cfg = analysis.cfg
    current = item.current
    previous = item.previous
    today = analysis.dataset.today
    decline_ratio = 1 - cfg.crm_change_pct / 100
    reasons: list[dict[str, Any]] = []

    if (
        previous.visits >= cfg.crm_decline_min_previous_visits
        and current.visits <= previous.visits * decline_ratio
    ):
        reasons.append(
            {
                "code": "frequency_declined",
                "label": FOLLOW_UP_LABELS["frequency_declined"],
                "evidence": {
                    "previous_visits": previous.visits,
                    "current_visits": current.visits,
                },
            }
        )

    if (
        previous.play_minutes >= 120
        and current.play_minutes <= previous.play_minutes * decline_ratio
    ):
        reasons.append(
            {
                "code": "play_minutes_declined",
                "label": FOLLOW_UP_LABELS["play_minutes_declined"],
                "evidence": {
                    "previous_play_minutes": previous.play_minutes,
                    "current_play_minutes": current.play_minutes,
                },
            }
        )

    if (
        previous.avg_session_minutes >= 60
        and current.avg_session_minutes <= previous.avg_session_minutes * 0.8
    ):
        reasons.append(
            {
                "code": "session_shorter",
                "label": FOLLOW_UP_LABELS["session_shorter"],
                "evidence": {
                    "previous_avg_session_minutes": previous.avg_session_minutes,
                    "current_avg_session_minutes": current.avg_session_minutes,
                },
            }
        )

    first_visit = item.customer.first_visit
    if first_visit is not None:
        first_days = (today - date.fromisoformat(first_visit)).days
        if 7 <= first_days <= 60 and item.customer.total_visits == 1:
            reasons.append(
                {
                    "code": "new_not_returned",
                    "label": FOLLOW_UP_LABELS["new_not_returned"],
                    "evidence": {
                        "first_visit_date": first_visit,
                        "days_since_first_visit": first_days,
                        "visits": item.customer.total_visits,
                    },
                }
            )

    days_since = item.days_since_last_visit
    if days_since is not None and days_since >= cfg.crm_inactive_days:
        reasons.append(
            {
                "code": "inactive",
                "label": FOLLOW_UP_LABELS["inactive"],
                "evidence": {"days_since_last_visit": days_since},
            }
        )

    if "high_value" in item.segments and any(
        reason["code"] == "frequency_declined" for reason in reasons
    ):
        reasons.append(
            {
                "code": "high_value_declining",
                "label": FOLLOW_UP_LABELS["high_value_declining"],
                "evidence": {"revenue_total": current.revenue_total},
            }
        )

    return reasons


def priority_score(analysis: PeriodAnalysis, item: CustomerPeriod) -> int:
    previous = item.previous.visits
    current = item.current.visits
    decline = min(1.0, max(0.0, (previous - current) / max(1, previous)))
    days_since = item.days_since_last_visit or 0
    inactivity = min(1.0, days_since / 90)
    revenue = analysis.revenue_180.get(item.key, 0)
    p90 = analysis.p90_revenue_180
    value = min(1.0, revenue / max(1.0, p90)) if p90 else 0.0
    score = round(100 * (0.50 * decline + 0.30 * inactivity + 0.20 * value))
    return max(0, min(100, score))


def priority_band(score: int) -> str:
    if score >= 70:
        return "high"
    if score >= 40:
        return "medium"
    return "low"


def risk_group(reasons: Sequence[dict[str, Any]]) -> str:
    codes = {reason["code"] for reason in reasons}
    if "inactive" in codes:
        return "inactive"
    if "frequency_declined" in codes or "high_value_declining" in codes:
        return "frequency_declined"
    if "play_minutes_declined" in codes or "session_shorter" in codes:
        return "duration_declined"
    return "other"


# --------------------------------------------------------------------------
# Bentuk keluaran
# --------------------------------------------------------------------------


def customer_item(
    analysis: PeriodAnalysis, item: CustomerPeriod
) -> dict[str, Any]:
    customer = item.customer
    expose = analysis.dataset.expose_contact
    phone = customer.phone if expose and customer.phone else None
    return {
        "customer_key": customer.key,
        "customer_id": customer.customer_id,
        "identity": customer.identity,
        "identity_verified": customer.identity == "account",
        "name": customer.name,
        "phone": phone,
        "wa_link": wa_link(phone) if expose else None,
        "first_seen_date": customer.first_visit,
        "last_visit_date": item.current.last_visit_date,
        "days_since_last_visit": item.days_since_last_visit,
        "visits": item.current.visits,
        "slots": item.current.slots,
        "play_minutes": item.current.play_minutes,
        "avg_session_minutes": item.avg_session_minutes,
        "revenue_total": item.current.revenue_total,
        "revenue_complete": item.current.revenue_complete,
        "status": item.status,
        "status_label": STATUS_LABELS[item.status],
        "segments": list(item.segments),
        "habit": {
            "quadrant": item.quadrant,
            "visits_per_month": item.visits_per_month,
            "avg_session_minutes": item.avg_session_minutes,
        },
    }


def visit_payload(block: VisitBlock) -> dict[str, Any]:
    statuses: list[str] = []
    for slot in block.slots:
        if slot.status not in statuses:
            statuses.append(slot.status)
    fields = sorted({slot.field_name for slot in block.slots if slot.field_name})
    addons: list[str] = []
    for slot in block.slots:
        for addon in slot.addons:
            if addon not in addons:
                addons.append(addon)
    created = [slot.created_at for slot in block.slots if slot.created_at]
    payment = next(
        (slot.payment_method for slot in block.slots if slot.payment_method), ""
    )
    payload: dict[str, Any] = {
        "visit_id": f"{block.day}T{minutes_to_hhmm(block.start)}",
        "date": block.day,
        "start_time": minutes_to_hhmm(block.start),
        "end_time": minutes_to_hhmm(block.end),
        "play_minutes": block.play_minutes,
        "slots": len(block.slots),
        "court_count": len({slot.field_id for slot in block.slots}),
        "field_names": fields,
        "status": block.slots[-1].status,
        "counts_as_visit": block.counts_as_visit,
        "price_total": block.revenue_total,
        "price_known": any(slot.price_known for slot in block.slots),
        "payment_method": payment,
        "addons": addons,
        "booking_refs": sorted(
            [
                {"source": slot.source, "booking_id": slot.booking_id}
                for slot in block.slots
            ],
            key=lambda ref: (ref["source"], ref["booking_id"]),
        ),
        "created_at": min(created) if created else None,
    }
    if len(statuses) > 1:
        payload["statuses"] = statuses
    return payload


# --------------------------------------------------------------------------
# Saran gabung tamu (P2, §16.5)
# --------------------------------------------------------------------------


def name_similarity(name_a: str, name_b: str) -> tuple[float, str]:
    """Skor 0–1 kemiripan nama tamu beserta alasan saran.

    Alasan: ``name_similar`` (salah satu awalan token), ``initials`` (inisial
    sama), atau ``typo`` (kemiripan karakter).
    """
    a = normalize_guest_name(name_a)
    b = normalize_guest_name(name_b)
    if not a or not b:
        return 0.0, "typo"
    if a == b:
        return 1.0, "name_similar"
    tokens_a = a.split()
    tokens_b = b.split()
    shorter, longer = (
        (tokens_a, tokens_b) if len(tokens_a) <= len(tokens_b) else (tokens_b, tokens_a)
    )
    if tokens_a != tokens_b and longer[: len(shorter)] == shorter:
        return round(min(0.95, 0.75 + 0.05 * len(shorter)), 2), "name_similar"
    initials_a = "".join(token[0] for token in tokens_a)
    initials_b = "".join(token[0] for token in tokens_b)
    ratio = SequenceMatcher(None, a, b).ratio()
    if initials_a and initials_a == initials_b and len(tokens_a) > 1:
        return round(max(ratio, 0.72), 2), "initials"
    return round(min(1.0, ratio), 2), "typo"


def duplicate_suggestions(
    dataset: CrmDataset,
    *,
    min_score: float,
    limit: int,
    offset: int,
) -> tuple[int, list[dict[str, Any]]]:
    """Pasangan tamu yang mungkin orang yang sama (hanya usul)."""
    guests = [
        customer
        for customer in dataset.visible_customers(include_guests=True)
        if customer.identity == "guest"
    ]
    pairs: list[dict[str, Any]] = []
    for index, left in enumerate(guests):
        for right in guests[index + 1 :]:
            score, reason = name_similarity(left.name, right.name)
            if score < min_score:
                continue
            # Kontak tujuan = nama lebih panjang / kunjungan lebih banyak.
            if (left.total_visits, len(left.name)) >= (
                right.total_visits,
                len(right.name),
            ):
                canonical, candidate = left, right
            else:
                canonical, candidate = right, left
            pairs.append(
                {
                    "canonical_key": canonical.key,
                    "canonical_name": canonical.name,
                    "candidate_key": candidate.key,
                    "candidate_name": candidate.name,
                    "score": score,
                    "reason": reason,
                    "evidence": {
                        "canonical_visits": canonical.total_visits,
                        "candidate_visits": candidate.total_visits,
                    },
                }
            )
    pairs.sort(
        key=lambda row: (
            -row["score"],
            row["canonical_key"],
            row["candidate_key"],
        )
    )
    return len(pairs), pairs[offset : offset + limit]
