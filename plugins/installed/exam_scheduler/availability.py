from datetime import date, timedelta


def chunk_date_range(start_date, end_date, max_span_days=7):
    """Split [start_date, end_date] into contiguous inclusive windows with (to - from).days <= max_span_days."""
    if isinstance(start_date, str):
        start_date = date.fromisoformat(start_date)
    if isinstance(end_date, str):
        end_date = date.fromisoformat(end_date)
    if end_date < start_date:
        return []

    chunks = []
    cur = start_date
    while cur <= end_date:
        win_end = min(end_date, cur + timedelta(days=max_span_days))
        chunks.append((cur.isoformat(), win_end.isoformat()))
        cur = win_end + timedelta(days=1)
    return chunks


def default_availability_fetcher(from_str, to_str):
    """Fetch /availability-data.json from the current Flask app."""
    from flask import current_app
    with current_app.test_client() as client:
        res = client.get(f'/availability-data.json?from={from_str}&to={to_str}')
        return res.status_code, res.get_json(silent=True)


def _dates_in_range(start_s, end_s):
    cur = date.fromisoformat(start_s)
    end = date.fromisoformat(end_s)
    out = []
    while cur <= end:
        out.append(cur.isoformat())
        cur += timedelta(days=1)
    return out


def _extract_hhmm(iso_dt):
    if not isinstance(iso_dt, str):
        return None, None
    if 'T' in iso_dt:
        d_part, t_part = iso_dt.split('T', 1)
        return d_part[:10], t_part[:5]
    return None, None


def fetch_live_availability(start_date_str, end_date_str, fetcher=None, room_ids=None):
    """Fetch live availability in <=7-day chunks, failing closed on any 503/error/unverified calendar."""
    fetch_fn = fetcher or default_availability_fetcher
    chunks = chunk_date_range(start_date_str, end_date_str, max_span_days=7)

    reservations = []
    unverified_intervals = []
    verified_rooms = set()
    chunk_reports = []

    for c_from, c_to in chunks:
        chunk_days = _dates_in_range(c_from, c_to)
        try:
            status_code, data = fetch_fn(c_from, c_to)
        except Exception:
            status_code, data = 503, None

        if status_code != 200 or not isinstance(data, dict):
            err_msg = (
                data.get('error')
                if isinstance(data, dict) and data.get('error')
                else f'Live room availability could not be verified (HTTP {status_code}).'
            )
            for d in chunk_days:
                unverified_intervals.append({
                    'room_id': None,
                    'date': d,
                    'start': '00:00',
                    'end': '24:00',
                    'reason': err_msg,
                })
            chunk_reports.append({'from': c_from, 'to': c_to, 'status': status_code, 'verified': False})
            continue

        calendars = data.get('calendars') or {}
        events = data.get('events') or []

        for ev in events:
            if not isinstance(ev, dict):
                continue
            rm = str(ev.get('room') or '').strip()
            d_s, s_hm = _extract_hhmm(ev.get('start'))
            _, e_hm = _extract_hhmm(ev.get('end'))
            if rm and d_s and s_hm and e_hm:
                reservations.append({
                    'room_id': rm,
                    'date': d_s,
                    'start': s_hm,
                    'end': e_hm,
                    'reason': str(ev.get('title') or ev.get('subject') or 'Existing calendar booking'),
                })

        if not calendars:
            for d in chunk_days:
                unverified_intervals.append({
                    'room_id': None,
                    'date': d,
                    'start': '00:00',
                    'end': '24:00',
                    'reason': 'No verified room calendars exist for this date range.',
                })
            chunk_reports.append({'from': c_from, 'to': c_to, 'status': status_code, 'verified': False})
            continue

        chunk_verified_lower = set()
        for cal in calendars.values():
            if not isinstance(cal, dict):
                continue
            rm = str(cal.get('room') or '').strip()
            freshness = cal.get('freshness') or {}
            f_status = freshness.get('status')
            f_window = freshness.get('window') or {}
            w_from = f_window.get('from')
            w_to = f_window.get('to')
            window_ok = True
            if w_from and w_to:
                window_ok = (w_from <= c_from) and (w_to >= c_to)

            if f_status == 'success' and window_ok and rm:
                verified_rooms.add(rm)
                chunk_verified_lower.add(rm.lower())
            elif rm:
                for d in chunk_days:
                    unverified_intervals.append({
                        'room_id': rm,
                        'date': d,
                        'start': '00:00',
                        'end': '24:00',
                        'reason': f'Room {rm} has unverified calendar freshness ({f_status or "unknown"}).',
                    })

        if room_ids:
            for rm_id in room_ids:
                if rm_id.lower() not in chunk_verified_lower:
                    for d in chunk_days:
                        unverified_intervals.append({
                            'room_id': rm_id,
                            'date': d,
                            'start': '00:00',
                            'end': '24:00',
                            'reason': f'Room {rm_id} does not have a verified calendar in /availability-data.json.',
                        })

        chunk_reports.append({'from': c_from, 'to': c_to, 'status': status_code, 'verified': True})

    return {
        'mode': 'live',
        'reservations': reservations,
        'unverified_intervals': unverified_intervals,
        'verified_rooms': sorted(verified_rooms),
        'chunks': chunk_reports,
    }


def get_simulated_availability(calendar):
    """Return simulated availability directly from calendar payload."""
    cal = calendar or {}
    return {
        'mode': 'simulated',
        'reservations': list(cal.get('room_reservations') or []),
        'unverified_intervals': list(cal.get('unverified_intervals') or []),
        'verified_rooms': None,
        'chunks': [],
    }
