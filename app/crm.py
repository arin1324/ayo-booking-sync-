"""Endpoint CRM read-only (fase P1, kontrak ``crm-6``).

Semua endpoint membaca database lokal; tidak ada request ke AYO. Fitur tulis
(interaksi, kampanye, gabung/pisah) belum tersedia pada fase ini.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Callable, Iterable

from fastapi import Depends, FastAPI, HTTPException, Query, Request

from . import clock
from .config import Config
from .crm_metrics import (
    DEFINITIONS_VERSION,
    FOLLOW_UP_DEFS,
    FOLLOW_UP_STATUS_DEFS,
    HABIT_LABELS,
    HABIT_NOTES,
    PERIOD_LABELS,
    SEGMENT_DEFS,
    STATUS_LABELS,
    STATUS_ORDER,
    CrmDataset,
    Customer,
    CustomerPeriod,
    Period,
    PeriodAnalysis,
    PeriodError,
    add_months,
    analyze,
    avg_gap_days,
    customer_item,
    data_window,
    follow_up_reasons,
    group_slots,
    month_bounds,
    parse_period,
    period_block,
    priority_band,
    priority_score,
    risk_group,
    visit_payload,
    wa_link,
)

MAX_RANGE_DAYS = 366


# --------------------------------------------------------------------------
# Helper bersama
# --------------------------------------------------------------------------


def _cfg(request: Request) -> Config:
    return request.app.state.cfg


def _require_crm(cfg: Config) -> None:
    if not cfg.crm_enabled:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "feature_disabled",
                "message": "Fitur CRM dimatikan (CRM_ENABLED=false).",
            },
        )


def _dataset(request: Request, cfg: Config) -> CrmDataset:
    return CrmDataset(request.app.state.db.conn(), cfg)


def _period_or_422(
    key: str | None, from_raw: str | None, to_raw: str | None, today: date
) -> Period:
    try:
        return parse_period(key, from_raw, to_raw, today)
    except PeriodError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": exc.code, "message": exc.message},
        ) from None


def _date_or_422(value: str | None, name: str) -> date | None:
    if value is None or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_parameter",
                "message": f"Parameter '{name}' harus tanggal YYYY-MM-DD.",
            },
        ) from None


def _range_or_422(
    from_raw: str | None, to_raw: str | None
) -> tuple[date | None, date | None]:
    start = _date_or_422(from_raw, "from")
    end = _date_or_422(to_raw, "to")
    if start is not None and end is not None:
        if start > end:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "invalid_period",
                    "message": "Parameter 'from' harus sebelum atau sama dengan 'to'.",
                },
            )
        if (end - start).days + 1 > MAX_RANGE_DAYS:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "invalid_period",
                    "message": f"Rentang tanggal maksimal {MAX_RANGE_DAYS} hari.",
                },
            )
    return start, end


def _in_range(value: date, start: date | None, end: date | None) -> bool:
    if start is not None and value < start:
        return False
    if end is not None and value > end:
        return False
    return True


def _envelope(analysis: PeriodAnalysis) -> dict[str, Any]:
    return {
        "generated_at": clock.utc_iso(),
        "definitions_version": DEFINITIONS_VERSION,
        "period": period_block(analysis.period),
        "data_window": data_window(analysis.dataset, analysis.period),
    }


def _status_counts(items: Iterable[CustomerPeriod]) -> dict[str, int]:
    counts = {code: 0 for code in STATUS_ORDER}
    for item in items:
        counts[item.status] += 1
    return counts


def _active_kpi(counts: dict[str, int]) -> int:
    return counts["new"] + counts["active"] + counts["declining"]


def _retention_core(analysis: PeriodAnalysis) -> dict[str, Any]:
    items = analysis.items
    active = [item for item in items if item.current.visits > 0]
    previous_active = [item for item in items if item.previous.visits > 0]
    previous_keys = {item.key for item in previous_active}
    current_keys = {item.key for item in active}
    retained = previous_keys & current_keys
    repeat = [item for item in active if item.current.visits >= 2]
    reactivated = [
        item
        for item in active
        if item.previous.visits == 0
        and item.customer.first_visit is not None
        and item.customer.first_visit < analysis.period.compare_start.isoformat()
    ]
    inactive_previous = len(items) - len(previous_active)
    return {
        "active_customers": len(active),
        "previous_active_customers": len(previous_active),
        "retained_customers": len(retained),
        "repeat_customers": len(repeat),
        "reactivated_customers": len(reactivated),
        "retention_pct": _pct(len(retained), len(previous_active)),
        "repeat_rate_pct": _pct(len(repeat), len(active)),
        "reactivation_pct": _pct(len(reactivated), inactive_previous),
        "_active_keys": current_keys,
        "_previous_keys": previous_keys,
    }


def _pct(part: int, whole: int) -> float | None:
    if whole <= 0:
        return None
    return round(part / whole * 100, 1)


def _shifted_period(period: Period) -> Period:
    compare_days = period.compare_days
    prior_end = period.compare_start - timedelta(days=1)
    prior_start = prior_end - timedelta(days=compare_days - 1)
    return Period(
        key="custom",
        start=period.compare_start,
        end=period.compare_end,
        compare_start=prior_start,
        compare_end=prior_end,
    )


def _analysis_for_range(
    dataset: CrmDataset,
    cfg: Config,
    start: date,
    end: date,
    compare_start: date,
    compare_end: date,
) -> PeriodAnalysis:
    period = Period(
        key="custom",
        start=start,
        end=end,
        compare_start=compare_start,
        compare_end=compare_end,
    )
    return analyze(dataset, period, cfg)


def _analysis_period(
    request: Request, period_key: str | None, from_raw: str | None, to_raw: str | None
) -> tuple[CrmDataset, Config, PeriodAnalysis]:
    cfg = _cfg(request)
    _require_crm(cfg)
    dataset = _dataset(request, cfg)
    period = _period_or_422(period_key, from_raw, to_raw, dataset.today)
    analysis = analyze(dataset, period, cfg)
    return dataset, cfg, analysis


def _customer_key_or_404(dataset: CrmDataset, key: str) -> Customer:
    customer = dataset.find_customer(key)
    if customer is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "not_found", "message": "Pelanggan tidak ditemukan."},
        )
    return customer


def _sort_value(item: CustomerPeriod, sort: str) -> Any:
    if sort == "visits":
        return item.current.visits
    if sort == "play_minutes":
        return item.current.play_minutes
    if sort == "revenue":
        return item.current.revenue_total
    if sort == "avg_session_minutes":
        return item.avg_session_minutes
    if sort == "first_seen":
        return item.customer.first_visit or ""
    if sort == "name":
        return item.customer.name.lower()
    return item.current.last_visit_date or ""


def _sort_items(
    items: list[CustomerPeriod], sort: str, order: str | None
) -> list[CustomerPeriod]:
    if sort not in (
        "last_visit",
        "visits",
        "play_minutes",
        "revenue",
        "name",
        "avg_session_minutes",
        "first_seen",
    ):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_parameter",
                "message": "Parameter 'sort' tidak dikenal.",
            },
        )
    if order not in (None, "asc", "desc"):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_parameter",
                "message": "Parameter 'order' harus 'asc' atau 'desc'.",
            },
        )
    chosen_order = order or ("asc" if sort == "name" else "desc")
    # Tie-breaker selalu ``customer_id`` naik (kontrak §4.4), termasuk saat
    # urutan utama menurun. Sort stabil dipakai agar nilai sama tetap urut.
    items.sort(key=lambda item: (item.customer.customer_id, item.customer.key))
    items.sort(
        key=lambda item: _sort_value(item, sort),
        reverse=chosen_order == "desc",
    )
    return items


def _matches(item: CustomerPeriod, needle: str, expose_contact: bool) -> bool:
    customer = item.customer
    fields = [customer.name, customer.username]
    if expose_contact:
        fields.extend([customer.phone, customer.email])
    return any(needle in (field or "").lower() for field in fields)


def _customer_list_payload(
    analysis: PeriodAnalysis,
    items: list[CustomerPeriod],
    *,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    page = items[offset : offset + limit]
    payload = _envelope(analysis)
    payload.update(
        {
            "total": len(items),
            "count": len(page),
            "limit": limit,
            "offset": offset,
            "customers": [customer_item(analysis, item) for item in page],
        }
    )
    return payload


def _bucket_points(
    analysis: PeriodAnalysis,
    *,
    granularity: str,
) -> list[dict[str, Any]]:
    dataset = analysis.dataset
    period = analysis.period
    points: list[dict[str, Any]] = []

    def add_bucket(start: date, end: date) -> None:
        visits = 0
        play_minutes = 0
        revenue = 0
        active = 0
        for item in analysis.items:
            metrics = dataset.activity(item.customer, start, end)
            if metrics.visits:
                active += 1
                visits += metrics.visits
                play_minutes += metrics.play_minutes
                revenue += metrics.revenue_total
        new_customers = sum(
            1
            for item in analysis.items
            if item.customer.first_visit is not None
            and start.isoformat()
            <= item.customer.first_visit
            <= end.isoformat()
        )
        total_customers = sum(
            1
            for item in analysis.items
            if item.customer.first_visit is not None
            and item.customer.first_visit <= end.isoformat()
        )
        points.append(
            {
                "date": start.isoformat(),
                "total_customers": total_customers,
                "new_customers": new_customers,
                "active_customers": active,
                "visits": visits,
                "play_minutes": play_minutes,
                "revenue_total": revenue,
            }
        )

    if granularity == "day":
        day = period.start
        while day <= period.end:
            add_bucket(day, day)
            day += timedelta(days=1)
    elif granularity == "week":
        start = period.start
        while start <= period.end:
            end = min(start + timedelta(days=6), period.end)
            add_bucket(start, end)
            start = end + timedelta(days=1)
    else:
        month = period.start.replace(day=1)
        while month <= period.end:
            first, last = month_bounds(month)
            add_bucket(max(first, period.start), min(last, period.end))
            month = add_months(month, 1)
    return points


def _finding(
    code: str, tone: str, message: str, value: float | int, unit: str
) -> dict[str, Any]:
    return {
        "code": code,
        "tone": tone,
        "message": message,
        "value": value,
        "unit": unit,
    }


def _comparison_block(
    analysis: PeriodAnalysis,
    previous: PeriodAnalysis,
    current_counts: dict[str, int],
    previous_counts: dict[str, int],
) -> dict[str, Any]:
    current_retention = _retention_core(analysis)
    previous_retention = _retention_core(previous)
    current_visits = sum(item.current.visits for item in analysis.items)
    previous_visits = sum(item.current.visits for item in previous.items)
    current_play = sum(item.current.play_minutes for item in analysis.items)
    previous_play = sum(item.current.play_minutes for item in previous.items)
    current_revenue = sum(item.current.revenue_total for item in analysis.items)
    previous_revenue = sum(item.current.revenue_total for item in previous.items)

    def metric(current: int, previous_value: int) -> dict[str, Any]:
        change = None
        if previous_value:
            change = round((current - previous_value) / previous_value * 100, 1)
        elif current:
            change = 100.0
        return {"current": current, "previous": previous_value, "change_pct": change}

    return {
        "total_customers": metric(
            sum(
                1
                for item in analysis.items
                if item.customer.first_visit is not None
                and item.customer.first_visit <= analysis.period.end.isoformat()
            ),
            sum(
                1
                for item in previous.items
                if item.customer.first_visit is not None
                and item.customer.first_visit <= previous.period.end.isoformat()
            ),
        ),
        "active_customers": metric(
            _active_kpi(current_counts), _active_kpi(previous_counts)
        ),
        "new_customers": metric(current_counts["new"], previous_counts["new"]),
        "repeat_customers": metric(
            current_retention["repeat_customers"],
            previous_retention["repeat_customers"],
        ),
        "reactivated_customers": metric(
            current_retention["reactivated_customers"],
            previous_retention["reactivated_customers"],
        ),
        "visits": metric(current_visits, previous_visits),
        "play_minutes": metric(current_play, previous_play),
        "revenue_total": metric(current_revenue, previous_revenue),
    }


def _findings(
    analysis: PeriodAnalysis, comparison: dict[str, Any], revenue: dict[str, Any]
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []

    def comparison_finding(
        key: str, up_code: str, down_code: str, label: str, unit: str
    ) -> None:
        change = comparison[key]["change_pct"]
        if change is None or abs(change) < 1:
            return
        code = up_code if change > 0 else down_code
        tone = "positive" if change > 0 else "warning"
        direction = "naik" if change > 0 else "turun"
        findings.append(
            _finding(
                code,
                tone,
                f"{label} {direction} {abs(change):.1f}% dibanding periode sebelumnya.",
                abs(change),
                unit,
            )
        )

    comparison_finding(
        "active_customers", "active_up", "active_down", "Jumlah pelanggan aktif", "pct"
    )
    comparison_finding(
        "new_customers", "new_up", "new_down", "Jumlah pelanggan baru", "pct"
    )
    comparison_finding("visits", "visits_up", "visits_down", "Jumlah kunjungan", "pct")
    comparison_finding(
        "play_minutes",
        "play_minutes_up",
        "play_minutes_down",
        "Total jam bermain",
        "pct",
    )
    comparison_finding(
        "revenue_total", "revenue_up", "revenue_down", "Nilai transaksi tercatat", "pct"
    )

    coverage = revenue["coverage"]["pct"]
    if coverage is not None and coverage < 80:
        findings.append(
            _finding(
                "revenue_coverage_low",
                "warning",
                f"Hanya {coverage:.1f}% kunjungan memiliki nilai transaksi. "
                "Total transaksi belum lengkap.",
                coverage,
                "pct",
            )
        )

    declining = sum(1 for item in analysis.items if item.status == "declining")
    if declining:
        findings.append(
            _finding(
                "declining_count",
                "warning",
                f"{declining} pelanggan mulai jarang bermain dan perlu ditindaklanjuti.",
                declining,
                "customers",
            )
        )

    window = data_window(analysis.dataset, analysis.period)
    if window["partial"]:
        findings.append(
            _finding(
                "history_partial",
                "neutral",
                f"Data tersedia sejak {window['history_start_date']}.",
                window["history_days"],
                "days",
            )
        )
    return findings[:8]


# --------------------------------------------------------------------------
# Endpoint
# --------------------------------------------------------------------------


def register_crm_routes(app: FastAPI, require_api_key: Callable[..., None]) -> None:
    @app.get("/crm/meta", dependencies=[Depends(require_api_key)])
    def crm_meta(request: Request) -> Any:
        cfg = _cfg(request)
        _require_crm(cfg)
        dataset = _dataset(request, cfg)
        period = parse_period("30d", None, None, dataset.today)
        active_slots = [
            slot
            for customer in dataset.visible_customers()
            for slot in customer.slots
            if slot.active and slot.day_obj <= dataset.today
        ]
        if not active_slots:
            revenue_capability = "none"
        elif all(slot.price_known for slot in active_slots):
            revenue_capability = "full"
        else:
            revenue_capability = "partial"

        thresholds = {
            "active_days": cfg.crm_inactive_days,
            "inactive_days": cfg.crm_inactive_days,
            "decline_ratio": cfg.crm_decline_ratio,
            "decline_min_previous_visits": cfg.crm_decline_min_previous_visits,
            "change_pct": int(cfg.crm_change_pct)
            if float(cfg.crm_change_pct).is_integer()
            else cfg.crm_change_pct,
            "regular_min_visits": cfg.crm_regular_min_visits,
            "high_value_percentile": int(cfg.crm_high_value_percentile)
            if float(cfg.crm_high_value_percentile).is_integer()
            else cfg.crm_high_value_percentile,
            "habit_method": cfg.crm_habit_method,
            "habit_visit_threshold": cfg.crm_habit_visit_threshold,
            "habit_duration_threshold": cfg.crm_habit_duration_threshold,
            "new_not_returned_min_days": 7,
            "new_not_returned_max_days": 60,
        }
        return {
            "definitions_version": DEFINITIONS_VERSION,
            "generated_at": clock.utc_iso(),
            "timezone": cfg.tz,
            "currency": "IDR",
            "periods": [
                {"key": key, "label": label} for key, label in PERIOD_LABELS
            ],
            "capabilities": {
                "customer_profiles": True,
                "customer_contact": cfg.expose_customer_contact,
                "customer_write": cfg.crm_write_enabled,
                "revenue": revenue_capability,
                "actual_duration": False,
                "player_identity": False,
                "coaching": False,
                "guests_as_customers": True,
                "interactions": False,
                "campaigns": False,
                "write_enabled": cfg.crm_write_enabled,
            },
            "thresholds": thresholds,
            "segments": [
                {"key": key, "label": label, "available": key != "coaching"}
                for key, label in SEGMENT_DEFS
            ],
            "follow_up_reasons": [
                {"code": code, "label": label} for code, label in FOLLOW_UP_DEFS
            ],
            "follow_up_statuses": [
                {"key": key, "label": label}
                for key, label in FOLLOW_UP_STATUS_DEFS
            ],
            "data_window": data_window(dataset, period),
            "warnings": [
                "Durasi bermain adalah durasi terjadwal, bukan durasi aktual.",
                "Nilai transaksi hanya mencakup booking dengan harga yang diketahui.",
                "Data coaching belum tersedia.",
            ],
        }

    @app.get("/crm/summary", dependencies=[Depends(require_api_key)])
    def crm_summary(
        request: Request,
        period: str | None = Query(default="30d"),
        from_: str | None = Query(default=None, alias="from"),
        to: str | None = Query(default=None),
    ) -> Any:
        dataset, cfg, analysis = _analysis_period(request, period, from_, to)
        previous = analyze(dataset, _shifted_period(analysis.period), cfg)
        counts = _status_counts(analysis.items)
        previous_counts = _status_counts(previous.items)
        retention = _retention_core(analysis)
        previous_retention = _retention_core(previous)

        visits = sum(item.current.visits for item in analysis.items)
        slots = sum(item.current.slots for item in analysis.items)
        play_minutes = sum(item.current.play_minutes for item in analysis.items)
        court_minutes = sum(item.current.court_minutes for item in analysis.items)
        cancelled = sum(item.current.cancelled_slots for item in analysis.items)
        upcoming = sum(
            len(dataset.upcoming_blocks(item.customer)) for item in analysis.items
        )
        visit_dates = [
            block.day
            for item in analysis.items
            for block in item.current.blocks
        ]
        revenue_total = sum(item.current.revenue_total for item in analysis.items)
        known_visits = sum(
            item.current.visits_with_known_price for item in analysis.items
        )
        revenue_slots = sum(item.current.revenue_slots for item in analysis.items)
        known_slots = sum(item.current.known_price_slots for item in analysis.items)
        coverage_pct = _pct(known_visits, visits)

        revenue = {
            "total": revenue_total,
            "currency": "IDR",
            "avg_per_visit": round(revenue_total / visits) if visits else 0,
            "coverage": {
                "visits_with_known_price": known_visits,
                "visits_total": visits,
                "pct": coverage_pct,
            },
            "basis": "booking_price",
            "complete": known_slots == revenue_slots and revenue_slots > 0,
        }
        comparison = _comparison_block(analysis, previous, counts, previous_counts)
        granularity = (
            "day"
            if analysis.period.days <= 62
            else ("week" if analysis.period.days <= 180 else "month")
        )
        guests = [item for item in analysis.items if item.customer.identity == "guest"]
        payload = _envelope(analysis)
        payload.update(
            {
                "customers": {
                    "total": len(analysis.items),
                    "new": counts["new"],
                    "active": _active_kpi(counts),
                    "repeat": retention["repeat_customers"],
                    "reactivated": retention["reactivated_customers"],
                    "declining": counts["declining"],
                    "inactive": counts["inactive"],
                    "status_counts": counts,
                },
                "activity": {
                    "visits": visits,
                    "slots": slots,
                    "play_minutes": play_minutes,
                    "court_minutes": court_minutes,
                    "avg_session_minutes": round(play_minutes / visits)
                    if visits
                    else 0,
                    "avg_gap_days": avg_gap_days(visit_dates),
                    "cancelled_slots": cancelled,
                    "upcoming_visits": upcoming,
                    "metric_basis": "booking_owner",
                    "duration_basis": "scheduled",
                },
                "revenue": revenue,
                "retention": {
                    "retention_pct": retention["retention_pct"],
                    "repeat_rate_pct": retention["repeat_rate_pct"],
                    "reactivation_pct": retention["reactivation_pct"],
                },
                "comparison": comparison,
                "trend": {
                    "granularity": granularity,
                    "points": _bucket_points(analysis, granularity=granularity),
                },
                "findings": _findings(analysis, comparison, revenue),
                "guests": {
                    "distinct_names": len(guests),
                    "slots": sum(item.current.slots for item in guests),
                    "visits": sum(item.current.visits for item in guests),
                },
            }
        )
        return payload

    @app.get("/crm/customers", dependencies=[Depends(require_api_key)])
    def crm_customers(
        request: Request,
        q: str | None = Query(default=None),
        period: str | None = Query(default="30d"),
        from_: str | None = Query(default=None, alias="from"),
        to: str | None = Query(default=None),
        status: str | None = Query(default=None),
        segment: str | None = Query(default=None),
        min_visits: int | None = Query(default=None, ge=0),
        max_visits: int | None = Query(default=None, ge=0),
        min_play_minutes: int | None = Query(default=None, ge=0),
        max_play_minutes: int | None = Query(default=None, ge=0),
        min_revenue: int | None = Query(default=None, ge=0),
        max_revenue: int | None = Query(default=None, ge=0),
        sort: str = Query(default="last_visit"),
        order: str | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        include_guests: bool = Query(default=True),
        include_deleted: bool = Query(default=False),
    ) -> Any:
        cfg = _cfg(request)
        _require_crm(cfg)
        dataset = _dataset(request, cfg)
        chosen_period = _period_or_422(period, from_, to, dataset.today)
        analysis = analyze(
            dataset, chosen_period, cfg, include_deleted=include_deleted
        )
        if status is not None and status not in STATUS_LABELS:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "invalid_parameter",
                    "message": "Parameter 'status' tidak dikenal.",
                },
            )
        if segment is not None and segment not in dict(SEGMENT_DEFS):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "invalid_parameter",
                    "message": "Parameter 'segment' tidak dikenal.",
                },
            )
        if q is not None and len(q.strip()) < 2:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "invalid_parameter",
                    "message": "Parameter 'q' minimal 2 karakter.",
                },
            )

        items = analysis.items
        if not include_guests:
            items = [
                item for item in items if item.customer.identity != "guest"
            ]
        if status is not None:
            items = [item for item in items if item.status == status]
        if segment is not None:
            items = [item for item in items if segment in item.segments]
        if q:
            needle = q.strip().lower()
            items = [
                item
                for item in items
                if _matches(item, needle, cfg.expose_customer_contact)
            ]
        if min_visits is not None:
            items = [
                item for item in items if item.current.visits >= min_visits
            ]
        if max_visits is not None:
            items = [
                item for item in items if item.current.visits <= max_visits
            ]
        if min_play_minutes is not None:
            items = [
                item
                for item in items
                if item.current.play_minutes >= min_play_minutes
            ]
        if max_play_minutes is not None:
            items = [
                item
                for item in items
                if item.current.play_minutes <= max_play_minutes
            ]
        if min_revenue is not None:
            items = [
                item
                for item in items
                if item.current.revenue_total >= min_revenue
            ]
        if max_revenue is not None:
            items = [
                item
                for item in items
                if item.current.revenue_total <= max_revenue
            ]

        _sort_items(items, sort, order)
        return _customer_list_payload(
            analysis, items, limit=limit, offset=offset
        )

    @app.get(
        "/crm/customers/{customer_key}", dependencies=[Depends(require_api_key)]
    )
    def crm_customer_profile(
        request: Request,
        customer_key: str,
        period: str | None = Query(default="30d"),
        from_: str | None = Query(default=None, alias="from"),
        to: str | None = Query(default=None),
    ) -> Any:
        cfg = _cfg(request)
        _require_crm(cfg)
        dataset = _dataset(request, cfg)
        customer = _customer_key_or_404(dataset, customer_key)
        chosen_period = _period_or_422(period, from_, to, dataset.today)
        analysis = analyze(dataset, chosen_period, cfg, include_deleted=True)
        item = analysis.by_key.get(customer.key)
        if item is None:
            raise HTTPException(
                status_code=404,
                detail={"code": "not_found", "message": "Pelanggan tidak ditemukan."},
            )

        lifetime = dataset.activity(customer, date(1970, 1, 1), dataset.today)
        lifetime_start = customer.first_visit
        lifetime_months = 1.0
        if lifetime_start is not None:
            lifetime_days = (
                dataset.today - date.fromisoformat(lifetime_start)
            ).days + 1
            lifetime_months = max(lifetime_days / 30, 1 / 30)
        lifetime_visits_per_month = round(
            lifetime.visits / lifetime_months, 1
        ) if lifetime.visits else 0.0

        expose = cfg.expose_customer_contact
        phone = customer.phone if expose and customer.phone else None
        reasons = follow_up_reasons(analysis, item)
        score = priority_score(analysis, item) if reasons else 0

        monthly: list[dict[str, Any]] = []
        end_month = dataset.today.replace(day=1)
        start_month = add_months(end_month, -11)
        for index in range(12):
            month = add_months(start_month, index)
            first, last = month_bounds(month)
            if dataset.history_start is not None and last < dataset.history_start:
                continue
            has_slots = any(
                first <= slot.day_obj <= last for slot in customer.slots
            )
            if not has_slots:
                continue
            metrics = dataset.activity(customer, first, last)
            monthly.append(
                {
                    "month": first.strftime("%Y-%m"),
                    "visits": metrics.visits,
                    "play_minutes": metrics.play_minutes,
                    "revenue_total": metrics.revenue_total,
                    "cancelled_slots": metrics.cancelled_slots,
                }
            )

        all_visits = lifetime.blocks[-5:]
        recent_bookings = [
            visit_payload(block) for block in reversed(all_visits)
        ]

        payload = _envelope(analysis)
        payload.update(
            {
                "customer": {
                    "customer_key": customer.key,
                    "customer_id": customer.customer_id,
                    "name": customer.name,
                    "first_name": customer.first_name,
                    "username": customer.username,
                    "phone": phone,
                    "wa_link": _safe_wa_link(phone, expose),
                    "email": customer.email if expose and customer.email else None,
                    "first_seen_date": customer.first_visit,
                    "deleted_in_ayo": customer.deleted,
                    "ayo_lifetime": {
                        "total_booking_success": customer.lifetime_success,
                        "total_booking_cancelled": customer.lifetime_cancelled,
                        "latest_booking_date": customer.lifetime_latest,
                        "note": "Seluruh riwayat menurut AYO, bukan periode analisis.",
                    },
                },
                "activity": {
                    "visits": lifetime.visits,
                    "slots": lifetime.slots,
                    "play_minutes": lifetime.play_minutes,
                    "court_minutes": lifetime.court_minutes,
                    "avg_session_minutes": lifetime.avg_session_minutes,
                    "avg_gap_days": avg_gap_days(customer.visit_dates),
                    "visits_per_month": lifetime_visits_per_month,
                    "last_visit_date": customer.last_visit,
                    "days_since_last_visit": item.days_since_last_visit,
                    "upcoming_visits": len(dataset.upcoming_blocks(customer)),
                    "cancelled_slots": lifetime.cancelled_slots,
                    "metric_basis": "booking_owner",
                    "duration_basis": "scheduled",
                },
                "change": {
                    "visits": _change_block(
                        item.current.visits, item.previous.visits
                    ),
                    "play_minutes": _change_block(
                        item.current.play_minutes, item.previous.play_minutes
                    ),
                    "avg_session_minutes": _change_block(
                        item.current.avg_session_minutes,
                        item.previous.avg_session_minutes,
                    ),
                },
                "habit": {
                    "quadrant": item.quadrant,
                    "quadrant_label": HABIT_LABELS[item.quadrant],
                    "pattern_note": HABIT_NOTES[item.quadrant],
                    "visits_per_month": lifetime_visits_per_month,
                    "avg_session_minutes": lifetime.avg_session_minutes,
                    "thresholds": {
                        "visits_per_month": analysis.habit_visit_threshold,
                        "avg_session_minutes": analysis.habit_duration_threshold,
                    },
                    "method": analysis.habit_method,
                },
                "revenue": {
                    "total": lifetime.revenue_total,
                    "avg_per_visit": round(
                        lifetime.revenue_total / lifetime.visits
                    )
                    if lifetime.visits
                    else 0,
                    "coverage": {
                        "visits_with_known_price": lifetime.visits_with_known_price,
                        "visits_total": lifetime.visits,
                        "pct": _pct(
                            lifetime.visits_with_known_price, lifetime.visits
                        ),
                    },
                    "basis": "booking_price",
                    "complete": lifetime.revenue_complete,
                },
                "status": item.status,
                "status_label": STATUS_LABELS[item.status],
                "segments": list(item.segments),
                "follow_up": {
                    "recommended": bool(reasons),
                    "priority_score": score,
                    "priority_band": priority_band(score),
                    "reasons": reasons,
                    "status": "not_contacted",
                    "last_contacted_at": None,
                    "next_follow_up_date": None,
                },
                "coaching": {
                    "available": False,
                    "reason": "data_coaching_not_available",
                },
                "monthly": monthly,
                "recent_bookings": recent_bookings,
                "recent_interactions": [],
            }
        )
        return payload

    @app.get(
        "/crm/customers/{customer_key}/bookings",
        dependencies=[Depends(require_api_key)],
    )
    def crm_customer_bookings(
        request: Request,
        customer_key: str,
        from_: str | None = Query(default=None, alias="from"),
        to: str | None = Query(default=None),
        include_cancelled: bool = Query(default=True),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ) -> Any:
        cfg = _cfg(request)
        _require_crm(cfg)
        dataset = _dataset(request, cfg)
        customer = _customer_key_or_404(dataset, customer_key)
        start, end = _range_or_422(from_, to)

        active = [
            slot
            for slot in customer.slots
            if slot.active and _in_range(slot.day_obj, start, end)
        ]
        blocks = group_slots(active)
        if include_cancelled:
            cancelled = [
                slot
                for slot in customer.slots
                if not slot.active and _in_range(slot.day_obj, start, end)
            ]
            blocks.extend(group_slots(cancelled, counts_as_visit=False))
        blocks.sort(key=lambda block: (block.day, block.start), reverse=True)
        total = len(blocks)
        page = blocks[offset : offset + limit]

        seen: dict[str, int] = {}
        visits: list[dict[str, Any]] = []
        for block in page:
            payload = visit_payload(block)
            visit_id = payload["visit_id"]
            count = seen.get(visit_id, 0) + 1
            seen[visit_id] = count
            if count > 1:
                payload["visit_id"] = f"{visit_id}-{count}"
            visits.append(payload)
        return {
            "total": total,
            "count": len(visits),
            "limit": limit,
            "offset": offset,
            "grouping": "contiguous_slots",
            "visits": visits,
        }

    @app.get(
        "/crm/customers/{customer_key}/activity",
        dependencies=[Depends(require_api_key)],
    )
    def crm_customer_activity(
        request: Request,
        customer_key: str,
        months: int = Query(default=12, ge=1, le=24),
    ) -> Any:
        cfg = _cfg(request)
        _require_crm(cfg)
        dataset = _dataset(request, cfg)
        customer = _customer_key_or_404(dataset, customer_key)

        points: list[dict[str, Any]] = []
        end_month = dataset.today.replace(day=1)
        for index in range(months - 1, -1, -1):
            month = add_months(end_month, -index)
            first, last = month_bounds(month)
            if dataset.history_start is not None and last < dataset.history_start:
                continue
            metrics = dataset.activity(customer, first, last)
            upcoming = [
                block
                for block in dataset.upcoming_blocks(customer)
                if first <= block.day_obj <= last
            ]
            points.append(
                {
                    "month": first.strftime("%Y-%m"),
                    "visits": metrics.visits,
                    "slots": metrics.slots,
                    "play_minutes": metrics.play_minutes,
                    "court_minutes": metrics.court_minutes,
                    "revenue_total": metrics.revenue_total,
                    "cancelled_slots": metrics.cancelled_slots,
                    "upcoming_visits": len(upcoming),
                }
            )
        return {"months": months, "points": points}

    @app.get(
        "/crm/customers/{customer_key}/transactions",
        dependencies=[Depends(require_api_key)],
    )
    def crm_customer_transactions(
        request: Request,
        customer_key: str,
        from_: str | None = Query(default=None, alias="from"),
        to: str | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        include_unknown: bool = Query(default=True),
    ) -> Any:
        cfg = _cfg(request)
        _require_crm(cfg)
        dataset = _dataset(request, cfg)
        customer = _customer_key_or_404(dataset, customer_key)
        start, end = _range_or_422(from_, to)

        all_blocks = group_slots(
            [
                slot
                for slot in customer.slots
                if slot.active
                and slot.day_obj <= dataset.today
                and _in_range(slot.day_obj, start, end)
            ]
        )
        visits_total = len(all_blocks)
        known_visits = sum(
            1
            for block in all_blocks
            if any(slot.price_known for slot in block.slots)
        )
        revenue_total = sum(block.revenue_total for block in all_blocks)
        transactions = [
            {
                "date": block.day,
                "visit_id": f"{block.day}T{_hhmm(block.start)}",
                "amount": block.revenue_total,
                "price_known": any(slot.price_known for slot in block.slots),
                "payment_method": next(
                    (
                        slot.payment_method
                        for slot in block.slots
                        if slot.payment_method
                    ),
                    "",
                ),
                "payment_rule": next(
                    (
                        slot.payment_rule
                        for slot in block.slots
                        if slot.payment_rule
                    ),
                    "",
                ),
                "addons": _block_addons(block),
                "booking_refs": [
                    {"source": slot.source, "booking_id": slot.booking_id}
                    for slot in block.slots
                ],
            }
            for block in all_blocks
            if include_unknown
            or any(slot.price_known for slot in block.slots)
        ]
        transactions.sort(key=lambda row: (row["date"], row["visit_id"]), reverse=True)
        total = len(transactions)
        page = transactions[offset : offset + limit]
        return {
            "summary": {
                "total": revenue_total,
                "avg_per_visit": round(revenue_total / visits_total)
                if visits_total
                else 0,
                "coverage": {
                    "visits_with_known_price": known_visits,
                    "visits_total": visits_total,
                    "pct": _pct(known_visits, visits_total),
                },
                "basis": "booking_price",
                "complete": known_visits == visits_total and visits_total > 0,
            },
            "total": total,
            "count": len(page),
            "limit": limit,
            "offset": offset,
            "transactions": page,
        }

    @app.get("/crm/habits", dependencies=[Depends(require_api_key)])
    def crm_habits(
        request: Request,
        period: str | None = Query(default="30d"),
        from_: str | None = Query(default=None, alias="from"),
        to: str | None = Query(default=None),
        quadrant: str | None = Query(default=None),
        sort: str = Query(default="play_minutes"),
        order: str | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ) -> Any:
        dataset, cfg, analysis = _analysis_period(request, period, from_, to)
        if quadrant is not None and quadrant not in HABIT_LABELS:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "invalid_parameter",
                    "message": "Parameter 'quadrant' tidak dikenal.",
                },
            )
        if sort not in ("visits", "play_minutes", "avg_session_minutes", "name"):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "invalid_parameter",
                    "message": "Parameter 'sort' tidak dikenal.",
                },
            )
        if order not in (None, "asc", "desc"):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "invalid_parameter",
                    "message": "Parameter 'order' harus 'asc' atau 'desc'.",
                },
            )

        active = analysis.active_items
        total_play = sum(item.current.play_minutes for item in analysis.items)
        total_court = sum(item.current.court_minutes for item in analysis.items)
        avg_visits = (
            sum(item.current.visits for item in active) / len(active)
            if active
            else 0.0
        )
        avg_session = (
            sum(item.current.play_minutes for item in active)
            / sum(item.current.visits for item in active)
            if active
            else 0.0
        )

        quadrants: list[dict[str, Any]] = []
        for key in ("often_long", "often_short", "rare_long", "rare_short"):
            members = [item for item in active if item.quadrant == key]
            quadrants.append(
                {
                    "key": key,
                    "label": HABIT_LABELS[key],
                    "customers": len(members),
                    "share_pct": _pct(len(members), len(active)),
                    "play_minutes": sum(
                        item.current.play_minutes for item in members
                    ),
                }
            )

        trend_points: list[dict[str, Any]] = []
        end_month = dataset.today.replace(day=1)
        for index in range(11, -1, -1):
            month = add_months(end_month, -index)
            first, last = month_bounds(month)
            if dataset.history_start is not None and last < dataset.history_start:
                continue
            month_visits = 0
            month_play = 0
            month_customers = 0
            for item in analysis.items:
                metrics = dataset.activity(item.customer, first, last)
                if metrics.visits:
                    month_customers += 1
                    month_visits += metrics.visits
                    month_play += metrics.play_minutes
            trend_points.append(
                {
                    "month": first.strftime("%Y-%m"),
                    "avg_visits": round(month_visits / month_customers, 1)
                    if month_customers
                    else 0.0,
                    "avg_session_minutes": round(month_play / month_visits)
                    if month_visits
                    else 0,
                    "play_minutes": month_play,
                    "customers_analyzed": month_customers,
                }
            )

        decline_ratio = 1 - cfg.crm_change_pct / 100
        compared = [
            item
            for item in analysis.items
            if item.previous.visits >= cfg.crm_decline_min_previous_visits
        ]
        frequency_down = [
            item
            for item in compared
            if item.current.visits <= item.previous.visits * decline_ratio
        ]
        frequency_up = [
            item
            for item in compared
            if item.current.visits >= item.previous.visits * (2 - decline_ratio)
        ]
        duration_base = [
            item for item in analysis.items if item.previous.avg_session_minutes >= 60
        ]
        duration_down = [
            item
            for item in duration_base
            if item.current.avg_session_minutes
            <= item.previous.avg_session_minutes * 0.8
        ]
        duration_up = [
            item
            for item in duration_base
            if item.current.avg_session_minutes
            >= item.previous.avg_session_minutes * 1.2
        ]

        def top(
            members: list[CustomerPeriod], *, by: str
        ) -> list[dict[str, Any]]:
            rows = []
            for item in members:
                previous = (
                    item.previous.visits
                    if by == "visits"
                    else item.previous.avg_session_minutes
                )
                current = (
                    item.current.visits
                    if by == "visits"
                    else item.current.avg_session_minutes
                )
                change = (
                    round((current - previous) / previous * 100, 1)
                    if previous
                    else None
                )
                rows.append(
                    {
                        "customer_key": item.key,
                        "name": item.customer.name,
                        "previous": previous,
                        "current": current,
                        "change_pct": change,
                    }
                )
            rows.sort(key=lambda row: row["change_pct"] or 0)
            return rows[:5]

        items = [
            item
            for item in analysis.active_items
            if quadrant is None or item.quadrant == quadrant
        ]
        items.sort(key=lambda item: (item.customer.customer_id, item.customer.key))
        if sort == "name":
            items.sort(
                key=lambda item: item.customer.name.lower(),
                reverse=(order or "asc") == "desc",
            )
        else:
            key = {
                "visits": lambda item: item.current.visits,
                "play_minutes": lambda item: item.current.play_minutes,
                "avg_session_minutes": lambda item: item.avg_session_minutes,
            }[sort]
            items.sort(
                key=key,
                reverse=(order or "desc") == "desc",
            )

        payload = _envelope(analysis)
        payload.update(
            {
                "summary": {
                    "customers_analyzed": len(active),
                    "avg_visits": round(avg_visits, 1),
                    "avg_session_minutes": round(avg_session),
                    "avg_play_minutes_per_customer": round(
                        total_play / len(active)
                    )
                    if active
                    else 0,
                    "total_play_minutes": total_play,
                    "total_court_minutes": total_court,
                    "thresholds": {
                        "visits_per_month": analysis.habit_visit_threshold,
                        "avg_session_minutes": analysis.habit_duration_threshold,
                    },
                    "method": analysis.habit_method,
                    "metric_basis": "booking_owner",
                    "duration_basis": "scheduled",
                },
                "trend": {"granularity": "month", "points": trend_points},
                "quadrants": quadrants,
                "changes": {
                    "thresholds": {
                        "change_pct": cfg.crm_change_pct,
                        "min_previous_visits": cfg.crm_decline_min_previous_visits,
                    },
                    "frequency_down": len(frequency_down),
                    "frequency_up": len(frequency_up),
                    "duration_down": len(duration_down),
                    "duration_up": len(duration_up),
                    "top_frequency_down": top(frequency_down, by="visits"),
                    "top_duration_down": top(duration_down, by="session"),
                },
            }
        )
        return _customer_list_payload(
            analysis, items, limit=limit, offset=offset
        ) | {
            key: payload[key]
            for key in ("summary", "trend", "quadrants", "changes")
        }

    @app.get("/crm/retention", dependencies=[Depends(require_api_key)])
    def crm_retention(
        request: Request,
        period: str | None = Query(default="30d"),
        from_: str | None = Query(default=None, alias="from"),
        to: str | None = Query(default=None),
        months: int = Query(default=12, ge=1, le=24),
    ) -> Any:
        dataset, cfg, analysis = _analysis_period(request, period, from_, to)
        retention = _retention_core(analysis)
        previous = analyze(dataset, _shifted_period(analysis.period), cfg)
        previous_retention = _retention_core(previous)

        def reasons_for(check: PeriodAnalysis) -> list[list[dict[str, Any]]]:
            return [
                follow_up_reasons(check, item)
                for item in check.items
            ]

        current_reasons = reasons_for(analysis)
        at_risk = [reasons for reasons in current_reasons if reasons]
        previous_at_risk = [
            reasons for reasons in reasons_for(previous) if reasons
        ]

        groups = {
            "inactive": 0,
            "frequency_declined": 0,
            "duration_declined": 0,
            "other": 0,
        }
        for reasons in at_risk:
            groups[risk_group(reasons)] += 1

        trend_points: list[dict[str, Any]] = []
        end_month = dataset.today.replace(day=1)
        for index in range(months - 1, -1, -1):
            month = add_months(end_month, -index)
            first, last = month_bounds(month)
            if dataset.history_start is not None and last < dataset.history_start:
                continue
            previous_first, previous_last = month_bounds(
                add_months(first, -1)
            )
            snapshot = _analysis_for_range(
                dataset,
                cfg,
                max(first, dataset.history_start or first),
                min(last, dataset.today),
                previous_first,
                min(previous_last, dataset.today),
            )
            snapshot_retention = _retention_core(snapshot)
            snapshot_at_risk = sum(
                1
                for item in snapshot.items
                if follow_up_reasons(snapshot, item)
            )
            trend_points.append(
                {
                    "month": first.strftime("%Y-%m"),
                    "retention_pct": snapshot_retention["retention_pct"],
                    "active_customers": snapshot_retention["active_customers"],
                    "at_risk_customers": snapshot_at_risk,
                }
            )

        def change_block(current: Any, previous_value: Any) -> dict[str, Any]:
            change = None
            if isinstance(current, (int, float)) and isinstance(
                previous_value, (int, float)
            ):
                if previous_value:
                    change = round(
                        (current - previous_value) / previous_value * 100, 1
                    )
                elif current:
                    change = 100.0
            return {
                "current": current,
                "previous": previous_value,
                "change_pct": change,
            }

        payload = _envelope(analysis)
        payload.update(
            {
                "summary": {
                    "active_customers": retention["active_customers"],
                    "at_risk_customers": len(at_risk),
                    "repeat_customers": retention["repeat_customers"],
                    "reactivated_customers": retention["reactivated_customers"],
                    "retention_pct": retention["retention_pct"],
                    "repeat_rate_pct": retention["repeat_rate_pct"],
                    "reactivation_pct": retention["reactivation_pct"],
                },
                "comparison": {
                    "retention_pct": change_block(
                        retention["retention_pct"],
                        previous_retention["retention_pct"],
                    ),
                    "at_risk_customers": change_block(
                        len(at_risk), len(previous_at_risk)
                    ),
                    "reactivated_customers": change_block(
                        retention["reactivated_customers"],
                        previous_retention["reactivated_customers"],
                    ),
                },
                "trend": {"granularity": "month", "points": trend_points},
                "risk_groups": [
                    {
                        "key": "frequency_declined",
                        "label": "Jarang Bermain",
                        "customers": groups["frequency_declined"],
                        "share_pct": _pct(groups["frequency_declined"], len(at_risk)),
                    },
                    {
                        "key": "duration_declined",
                        "label": "Durasi Menurun",
                        "customers": groups["duration_declined"],
                        "share_pct": _pct(groups["duration_declined"], len(at_risk)),
                    },
                    {
                        "key": "inactive",
                        "label": f"Tanpa Kunjungan > {cfg.crm_inactive_days} Hari",
                        "customers": groups["inactive"],
                        "share_pct": _pct(groups["inactive"], len(at_risk)),
                    },
                    {
                        "key": "other",
                        "label": "Alasan Lain",
                        "customers": groups["other"],
                        "share_pct": _pct(groups["other"], len(at_risk)),
                    },
                ],
            }
        )
        return payload


# --------------------------------------------------------------------------
# Helper kecil
# --------------------------------------------------------------------------


def _safe_wa_link(phone: str | None, expose: bool) -> str | None:
    if not expose:
        return None
    return wa_link(phone)


def _change_block(current: int, previous: int) -> dict[str, Any]:
    change = None
    if previous:
        change = round((current - previous) / previous * 100, 1)
    elif current:
        change = 100.0
    return {"current": current, "previous": previous, "change_pct": change}


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _block_addons(block: Any) -> list[str]:
    addons: list[str] = []
    for slot in block.slots:
        for addon in slot.addons:
            if addon not in addons:
                addons.append(addon)
    return addons
