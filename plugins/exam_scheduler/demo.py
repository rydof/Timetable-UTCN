"""Local demo: the real frontend and this plugin on UTCN sample data.

    cd frontend && npm ci && npm run build && cd ..
    python -m plugins.exam_scheduler.demo          # http://127.0.0.1:5050/?tab=exams

Runs on any OS (the full application needs Linux for its file locks). It
keeps its database in data/exam-demo.db, so rooms, faculties, favourites and
sessions survive a restart; the first start fills it with eight rooms of AC,
IE and Architecture (FAU), two of them shared by AC and IE (see
demo_files/README.md for the scenarios). ``--fresh`` starts over from that sample state. The
timetable is simulated and the sample series files can be imported. There is
no login, so bind it to localhost only. The other tabs show empty data.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from flask import Flask, jsonify, send_from_directory

from plugins import register_plugins
from plugins.exam_scheduler import samples

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / 'frontend' / 'dist'
DEFAULT_DB = ROOT / 'data' / 'exam-demo.db'


def create_app(db_path=None, fresh=False):
    path = Path(db_path or DEFAULT_DB)
    path.parent.mkdir(parents=True, exist_ok=True)
    if fresh:
        path.unlink(missing_ok=True)
    db = samples.sqlite_db(path)
    with db() as conn:
        samples.DEMO.seed(conn)      # only the first time: later edits are kept
    app = Flask(__name__, static_folder=None)
    register_plugins(app, services={
        'is_admin': lambda: True,
        'csrf_valid': lambda: True,
        'csrf_token': lambda: 'demo',
        'db': db,
        'room_inventory': samples.DEMO.inventory,
        'room_availability': samples.DEMO.simulated_availability,
        'demo': True,
    })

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
    parser.add_argument('--db', type=Path, default=DEFAULT_DB, help='SQLite file (kept between runs)')
    parser.add_argument('--fresh', action='store_true', help='delete the database and start from the samples')
    args = parser.parse_args()
    print(f'Exam planner demo: http://127.0.0.1:{args.port}/?tab=exams  (database: {args.db})')
    create_app(args.db, args.fresh).run(host='127.0.0.1', port=args.port, debug=False)
