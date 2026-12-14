"""Local demo: the real frontend and this plugin on UTCN sample data.

    cd frontend && npm ci && npm run build && cd ..
    python -m plugins.exam_scheduler.demo          # http://127.0.0.1:5050/?tab=exams

    python -m plugins.exam_scheduler.demo --set scenarios   # the four scenarios only
    python -m plugins.exam_scheduler.demo --real            # the real UTCN calendars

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

``--real`` (Linux only, like the Timetable) plans on the Timetable's own room
calendars instead: every room of the publisher CSV, with its occupancy read
the way the real site reads it (app.py, data/app.db, playwright_captures/).
The first run, and every run with ``--import``, fetches them with the
Timetable's own import (setup.sh: the CSV, then a full import of every
calendar from Outlook, which takes a few minutes in the background; *Run*
refuses until it ends). The rooms of the ``full`` set that have a real
calendar (samples.REAL_ROOMS) start with its capacities and faculties; give
the others theirs on the Rooms screen. Its own database:
data/exam-demo-real.db. The Schedule and Live tabs show the real timetable.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_from_directory

from plugins import register_plugins
from plugins.exam_scheduler import samples, store

DEMO_SECRETARIES = (
    ('secretariat.ac@utcluj.ro', 'AC'),
    ('secretariat.ie@utcluj.ro', 'IE'),
    ('secretariat.fau@utcluj.ro', 'FAU'),
    ('secretariat.etti@utcluj.ro', 'ETTI'),
)

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / 'frontend' / 'dist'
DEFAULT_DB = ROOT / 'data' / 'exam-demo-full.db'
# There is no login, so the demo answers only when it is addressed as this
# computer: a web page whose own domain points at 127.0.0.1 (DNS rebinding)
# gets nothing.
LOCAL_HOSTS = frozenset({'127.0.0.1', 'localhost', '[::1]'})
SETS = {'full': (samples.FULL, DEFAULT_DB),
        'scenarios': (samples.SCENARIOS, ROOT / 'data' / 'exam-demo-scenarios.db')}
REAL_DB = ROOT / 'data' / 'exam-demo-real.db'
# Read-only timetable data the Schedule and Live tabs load, in --real mode.
TIMETABLE_JSON = ('/calendars.json', '/events.json', '/departures.json')


def load_timetable():
    """The Timetable itself (app.py), for --real. It reads data/ and
    playwright_captures/ relative to the repository, and starts no hourly
    import or cleanup of its own here."""
    os.chdir(ROOT)
    os.environ['DISABLE_BACKGROUND_TASKS'] = '1'
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import app as timetable
    timetable.init_db()
    return timetable


def import_calendars(timetable):
    """The Timetable's setup (setup.sh): room calendars from the publisher
    CSV, then a full import, detached like the admin page's (its log is
    playwright_captures/extract_stdout.txt)."""
    timetable.migrate_from_files()
    for script in ('populate_calendars_from_csv.py', 'enforce_csv_full_update.py'):
        subprocess.run([sys.executable, str(ROOT / 'tools' / script)], cwd=ROOT, check=True)
    timetable._launch_full_extraction()


def create_app(db_path=None, fresh=False, sample_set=samples.DEMO, timetable=None):
    """``timetable``: the loaded app.py module (--real), else simulated data."""
    path = Path(db_path or (REAL_DB if timetable else DEFAULT_DB))
    path.parent.mkdir(parents=True, exist_ok=True)
    if fresh:
        path.unlink(missing_ok=True)
    db = samples.sqlite_db(path)
    if timetable:
        inventory, availability = (timetable._room_inventory_for_plugins,
                                   timetable._availability_for_plugins)
        with db() as conn:
            samples.seed_real(conn, inventory(), sample_set)   # only the first time
    else:
        inventory, availability = sample_set.inventory, sample_set.simulated_availability
        with db() as conn:
            sample_set.seed(conn)        # only the first time: later edits are kept
    with db() as conn:
        store.ensure_schema(conn)
        if not store.secretaries(conn):
            for email, fac in DEMO_SECRETARIES:
                if store.faculty_exists(conn, fac):
                    store.add_secretary(conn, email, fac)
    app = Flask(__name__, static_folder=None)

    def _demo_role():
        role = (request.headers.get('X-Demo-Role') or request.args.get('demo_role') or 'admin').strip().lower()
        return role if role in ('admin', 'secretary', 'user') else 'admin'

    def _demo_email():
        role = _demo_role()
        if role == 'admin':
            return 'admin@utcluj.ro'
        if role == 'secretary':
            return (request.headers.get('X-Demo-Email') or request.args.get('demo_email')
                    or 'secretariat.ac@utcluj.ro').strip().lower()
        return None

    register_plugins(app, services={
        'is_admin': lambda: _demo_role() in ('admin', 'secretary'),
        'is_platform_admin': lambda: _demo_role() == 'admin',
        'current_user_email': _demo_email,
        'csrf_valid': lambda: True,
        'csrf_token': lambda: 'demo',
        'db': db,
        'samples': sample_set,
        'room_inventory': inventory,
        'room_availability': availability,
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
        resp = send_from_directory(DIST, 'index.html')
        resp.headers['Cache-Control'] = 'no-store'
        return resp

    @app.get('/assets/<path:name>')
    def assets(name):
        return send_from_directory(DIST / 'assets', name)

    if timetable:
        # The other tabs read the real timetable through the Timetable itself.
        real = timetable.app.test_client()

        def forward():
            answer = real.get(request.path, query_string=request.args)
            return Response(answer.get_data(), answer.status_code, content_type=answer.content_type)
        for route in TIMETABLE_JSON:
            app.add_url_rule(route, route, forward)
        return app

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
    parser.add_argument('--real', action='store_true',
                        help="plan on the Timetable's real room calendars (Linux only)")
    parser.add_argument('--import', dest='import_calendars', action='store_true',
                        help='with --real: import the calendars again (done on the first run)')
    args = parser.parse_args()
    if args.import_calendars and not args.real:
        parser.error('--import needs --real')
    sample_set, default_db = SETS[args.set]
    timetable = None
    if args.real:
        default_db = REAL_DB
        timetable = load_timetable()
        if args.import_calendars or not Path(args.db or REAL_DB).exists():
            print('Importing the real calendars in the background '
                  '(log: playwright_captures/extract_stdout.txt) ...')
            import_calendars(timetable)
    db = args.db or default_db
    label = 'real calendars' if args.real else args.set
    print(f'Exam planner demo ({label}): http://127.0.0.1:{args.port}/?tab=exams  (database: {db})')
    create_app(db, args.fresh, sample_set, timetable).run(host='127.0.0.1', port=args.port, debug=False)
