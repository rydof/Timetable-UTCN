"""Local demo: the real frontend and this plugin on UTCN sample data.

    cd frontend && npm ci && npm run build && cd ..
    python -m plugins.exam_scheduler.demo          # http://127.0.0.1:5050/?tab=exams

    python -m plugins.exam_scheduler.demo --set scenarios   # the four scenarios only

Runs on any OS (the full application needs Linux for its file locks). Two
sample sets: ``full`` (default) has every series of AC (Calculatoare and CTI),
IE and Architecture (FAU), about 250 exams and 19 rooms
(demo_files/full/README.md); ``scenarios`` has 24 exams and 8 rooms for the
four demonstration scenarios (demo_files/README.md). Each set keeps its own
database (data/exam-demo-full.db, data/exam-demo-scenarios.db), so rooms,
faculties, favourites and sessions survive a restart; ``--fresh`` starts over
from the sample state. The timetable is simulated and the sample series files
can be imported with *Load demo files*. There is no login, so bind it to
localhost only. The other tabs show empty data.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import re

from flask import Flask, jsonify, request, send_from_directory

from plugins import register_plugins
from plugins.exam_scheduler import samples

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / 'frontend' / 'dist'
DEFAULT_DB = ROOT / 'data' / 'exam-demo-full.db'
# There is no login, so the demo answers only when it is addressed as this
# computer: a web page whose own domain points at 127.0.0.1 (DNS rebinding)
# gets nothing.
LOCAL_HOSTS = frozenset({'127.0.0.1', 'localhost', '[::1]'})
SETS = {'full': (samples.FULL, DEFAULT_DB),
        'scenarios': (samples.SCENARIOS, ROOT / 'data' / 'exam-demo-scenarios.db')}


def create_app(db_path=None, fresh=False, sample_set=samples.DEMO):
    path = Path(db_path or DEFAULT_DB)
    path.parent.mkdir(parents=True, exist_ok=True)
    if fresh:
        path.unlink(missing_ok=True)
    db = samples.sqlite_db(path)
    with db() as conn:
        sample_set.seed(conn)        # only the first time: later edits are kept
    app = Flask(__name__, static_folder=None)
    register_plugins(app, services={
        'is_admin': lambda: True,
        'is_platform_admin': lambda: True,
        'csrf_valid': lambda: True,
        'csrf_token': lambda: 'demo',
        'db': db,
        'samples': sample_set,
        'room_inventory': sample_set.inventory,
        'room_availability': sample_set.simulated_availability,
        'demo': True,
    })

    @app.before_request
    def local_only():
        if re.sub(r':\d+$', '', request.host.lower()) not in LOCAL_HOSTS:
            return 'The demo answers only on localhost.', 403
        return None

    @app.get('/')
    def index():
        if not (DIST / 'index.html').exists():
            return ('Build the frontend first: cd frontend && npm ci && npm run build', 503)
        return send_from_directory(DIST, 'index.html')

    @app.get('/assets/<path:name>')
    def assets(name):
        return send_from_directory(DIST / 'assets', name)

    # Empty timetable endpoints so the other tabs load without errors.
    app.add_url_rule('/calendars.json', 'calendars', lambda: jsonify({}))
    app.add_url_rule('/events.json', 'events', lambda: jsonify([]))
    app.add_url_rule('/departures.json', 'departures', lambda: jsonify(
        {'events': [], 'buildings': {}, 'today': '', 'tomorrow': ''}))
    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=5050)
    parser.add_argument('--set', choices=SETS, default='full', help='sample set (default: full)')
    parser.add_argument('--db', type=Path, help='SQLite file, kept between runs (default: one per set)')
    parser.add_argument('--fresh', action='store_true', help='delete the database and start from the samples')
    args = parser.parse_args()
    sample_set, default_db = SETS[args.set]
    db = args.db or default_db
    print(f'Exam planner demo ({args.set}): http://127.0.0.1:{args.port}/?tab=exams  (database: {db})')
    create_app(db, args.fresh, sample_set).run(host='127.0.0.1', port=args.port, debug=False)
