from flask import Blueprint, Response, jsonify, request

from plugins.installed.exam_scheduler import availability as avail_mod
from plugins.installed.exam_scheduler.room_catalog import load_campus_rooms
from plugins.installed.exam_scheduler.solver import solve_schedule
from plugins.installed.exam_scheduler.synthetic_data import (
    exams_to_csv,
    get_scenario,
    list_scenarios,
)
from plugins.installed.exam_scheduler.validator import (
    parse_payload_text,
    validate_payload,
)

bp = Blueprint('plugin_exam_scheduler', __name__)


def _extract_payload(body):
    if not isinstance(body, dict):
        return None, [{'scope': 'payload', 'field': 'body', 'message': 'Request body must be a JSON object.'}]
    if isinstance(body.get('text'), str):
        parsed, parse_errors = parse_payload_text(body['text'], fmt=body.get('format', 'auto'))
        if parsed is None:
            return None, parse_errors
        merged = dict(parsed)
        for key in ('rooms', 'calendar'):
            if key not in merged and key in body:
                merged[key] = body[key]
        return merged, parse_errors
    return body, []


@bp.route('/scenarios', methods=['GET'])
def get_scenarios():
    return jsonify({'scenarios': list_scenarios()})


@bp.route('/scenarios/<scenario_id>/csv', methods=['GET'])
def get_scenario_csv(scenario_id):
    sc = get_scenario(scenario_id)
    if sc is None:
        return jsonify({'error': 'Scenario not found.'}), 404
    csv_text = exams_to_csv(sc['exams'])
    return Response(
        csv_text,
        status=200,
        mimetype='text/csv; charset=utf-8',
        headers={'Content-Disposition': f'attachment; filename="exams_{scenario_id}.csv"'},
    )


@bp.route('/campus-rooms', methods=['GET'])
def get_campus_rooms():
    limit = request.args.get('limit', default=36, type=int)
    rooms = load_campus_rooms(limit=limit)
    return jsonify({'rooms': rooms})


@bp.route('/validate', methods=['POST'])
def validate_endpoint():
    body = request.get_json(silent=True)
    payload, parse_errors = _extract_payload(body)
    if payload is None:
        return jsonify({'valid': False, 'errors': parse_errors, 'warnings': [], 'normalized': None})
    result = validate_payload(payload)
    if parse_errors:
        result['errors'] = parse_errors + result['errors']
        result['valid'] = False
    return jsonify(result)


@bp.route('/availability', methods=['GET'])
def availability_endpoint():
    start_s = (request.args.get('from') or '').strip()
    end_s = (request.args.get('to') or '').strip()
    if not start_s or not end_s:
        return jsonify({'error': 'Query parameters "from" and "to" (YYYY-MM-DD) are required.'}), 400
    try:
        res = avail_mod.fetch_live_availability(start_s, end_s)
    except ValueError:
        return jsonify({'error': 'Invalid date range.'}), 400
    return jsonify(res)


@bp.route('/solve', methods=['POST'])
def solve_endpoint():
    body = request.get_json(silent=True)
    payload, parse_errors = _extract_payload(body)
    if payload is None:
        return jsonify({'valid': False, 'errors': parse_errors}), 400

    val = validate_payload(payload)
    if parse_errors or not val['valid']:
        return jsonify({
            'valid': False,
            'errors': parse_errors + val['errors'],
        }), 400

    norm = val['normalized']
    cal = dict(norm['calendar'])
    mode = (body.get('availability_mode') or 'simulated').lower()
    if mode == 'live':
        room_ids = [r['id'] for r in norm['rooms']]
        live = avail_mod.fetch_live_availability(
            cal['start_date'],
            cal['end_date'],
            room_ids=room_ids,
        )
        cal['room_reservations'] = list(cal.get('room_reservations') or []) + live['reservations']
        cal['unverified_intervals'] = list(cal.get('unverified_intervals') or []) + live['unverified_intervals']

    result = solve_schedule(
        exams=norm['exams'],
        rooms=norm['rooms'],
        calendar=cal,
        pins=body.get('pins') or [],
        rejections=body.get('rejections') or [],
        previous_schedule=body.get('previous_schedule'),
        time_limit_sec=float(body.get('time_limit_sec', 2.0)),
    )
    if result['status'] == 'invalid_pins':
        return jsonify(result), 409
    return jsonify(result), 200


PLUGIN = {
    'id': 'exam_scheduler',
    'name': 'Exam Session Scheduler',
    'description': 'Exact room and 3-hour slot scheduler for pre-assigned exam days, supporting multi-room splits, spaced seating, professor feedback, and pinning.',
    'version': '2.0.0',
    'default_enabled': True,
    'has_frontend': True,
    'blueprint': bp,
}
