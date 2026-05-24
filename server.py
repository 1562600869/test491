#!/usr/bin/env python3
import sqlite3
import json
import os
import time
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from datetime import datetime, timedelta

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'time_tracker.db')


def init_db():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS clients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            client_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            hourly_rate INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (client_id) REFERENCES clients (id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS time_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT,
            description TEXT,
            duration_seconds INTEGER,
            created_at TEXT NOT NULL,
            FOREIGN KEY (project_id) REFERENCES projects (id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS tags (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            color TEXT DEFAULT '#3b82f6',
            created_at TEXT NOT NULL
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS time_entry_tags (
            time_entry_id INTEGER NOT NULL,
            tag_id INTEGER NOT NULL,
            PRIMARY KEY (time_entry_id, tag_id),
            FOREIGN KEY (time_entry_id) REFERENCES time_entries (id),
            FOREIGN KEY (tag_id) REFERENCES tags (id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS timer_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            started_at TEXT NOT NULL,
            paused_duration_seconds INTEGER DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'running',
            description TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (project_id) REFERENCES projects (id)
        )
    ''')

    conn.commit()
    conn.close()


def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def now_iso():
    return datetime.now().isoformat()


def parse_json_body(body):
    try:
        return json.loads(body) if body else {}
    except json.JSONDecodeError:
        return {}


def row_to_dict(row):
    return dict(row) if row else None


def rows_to_dict_list(rows):
    return [dict(row) for row in rows]


class RequestHandler(BaseHTTPRequestHandler):
    def send_json_response(self, status_code, data):
        self.send_response(status_code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, PUT, DELETE, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_text_response(self, status_code, content, content_type='text/plain; charset=utf-8'):
        self.send_response(status_code)
        self.send_header('Content-Type', content_type)
        self.send_header('Access-Control-Allow-Origin', '*')
        body = content.encode('utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_json_response(200, None)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        params = parse_qs(parsed.query)

        if path == '/' or path == '/index.html':
            self.serve_file('index.html')
            return

        if path == '/api/clients':
            self.get_clients()
        elif path.startswith('/api/clients/'):
            client_id = int(path.split('/')[-1])
            self.get_client(client_id)
        elif path == '/api/projects':
            self.get_projects()
        elif path.startswith('/api/projects/'):
            project_id = int(path.split('/')[-1])
            self.get_project(project_id)
        elif path == '/api/time-entries':
            self.get_time_entries(params)
        elif path == '/api/time-entries/running':
            self.get_running_timer()
        elif path.startswith('/api/time-entries/'):
            entry_id = int(path.split('/')[-1])
            self.get_time_entry(entry_id)
        elif path == '/api/timer-sessions/current':
            self.get_current_timer_session()
        elif path == '/api/tags':
            self.get_tags()
        elif path.startswith('/api/tags/'):
            tag_id = int(path.split('/')[-1])
            self.get_tag(tag_id)
        elif path == '/api/reports/daily':
            self.get_daily_report(params)
        elif path == '/api/reports/weekly':
            self.get_weekly_report(params)
        elif path == '/api/reports/monthly':
            self.get_monthly_report(params)
        elif path == '/api/bill':
            self.generate_bill(params)
        elif path == '/api/bill/export':
            self.export_bill(params)
        else:
            self.send_json_response(404, {'error': 'Not found'})

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        content_length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(content_length).decode('utf-8')
        data = parse_json_body(body)

        if path == '/api/clients':
            self.create_client(data)
        elif path == '/api/projects':
            self.create_project(data)
        elif path == '/api/tags':
            self.create_tag(data)
        elif path == '/api/timer-sessions':
            self.create_timer_session(data)
        elif path == '/api/timer-sessions/pause':
            self.pause_timer_session(data)
        elif path == '/api/timer-sessions/resume':
            self.resume_timer_session(data)
        elif path == '/api/timer-sessions/stop':
            self.stop_timer_session(data)
        elif path == '/api/time-entries/start':
            self.start_timer(data)
        elif path == '/api/time-entries/pause':
            self.pause_timer(data)
        elif path == '/api/time-entries/resume':
            self.resume_timer(data)
        elif path == '/api/time-entries/stop':
            self.stop_timer(data)
        elif path.startswith('/api/time-entries/') and path.endswith('/tags'):
            entry_id = int(path.split('/')[-2])
            self.add_tag_to_entry(entry_id, data)
        elif path == '/api/time-entries':
            self.create_time_entry(data)
        else:
            self.send_json_response(404, {'error': 'Not found'})

    def do_PUT(self):
        parsed = urlparse(self.path)
        path = parsed.path
        content_length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(content_length).decode('utf-8')
        data = parse_json_body(body)

        if path.startswith('/api/clients/'):
            client_id = int(path.split('/')[-1])
            self.update_client(client_id, data)
        elif path.startswith('/api/projects/'):
            project_id = int(path.split('/')[-1])
            self.update_project(project_id, data)
        elif path.startswith('/api/timer-sessions/'):
            session_id = int(path.split('/')[-1])
            self.update_timer_session(session_id, data)
        elif path.startswith('/api/time-entries/'):
            entry_id = int(path.split('/')[-1])
            self.update_time_entry(entry_id, data)
        elif path.startswith('/api/tags/'):
            tag_id = int(path.split('/')[-1])
            self.update_tag(tag_id, data)
        else:
            self.send_json_response(404, {'error': 'Not found'})

    def do_DELETE(self):
        parsed = urlparse(self.path)
        path = parsed.path
        parts = path.split('/')

        if path.startswith('/api/clients/'):
            client_id = int(parts[-1])
            self.delete_client(client_id)
        elif path.startswith('/api/projects/'):
            project_id = int(parts[-1])
            self.delete_project(project_id)
        elif path.startswith('/api/timer-sessions/'):
            session_id = int(parts[-1])
            self.delete_timer_session(session_id)
        elif path.startswith('/api/time-entries/'):
            if len(parts) >= 5 and parts[-2] == 'tags':
                entry_id = int(parts[-3])
                tag_id = int(parts[-1])
                self.remove_tag_from_entry(entry_id, tag_id)
            else:
                entry_id = int(parts[-1])
                self.delete_time_entry(entry_id)
        elif path.startswith('/api/tags/'):
            tag_id = int(parts[-1])
            self.delete_tag(tag_id)
        else:
            self.send_json_response(404, {'error': 'Not found'})

    def serve_file(self, filename):
        filepath = os.path.join(os.path.dirname(os.path.abspath(__file__)), filename)
        if os.path.exists(filepath):
            with open(filepath, 'r', encoding='utf-8') as f:
                content = f.read()
            self.send_text_response(200, content, 'text/html; charset=utf-8')
        else:
            self.send_json_response(404, {'error': 'File not found'})

    def get_clients(self):
        conn = get_db_connection()
        clients = conn.execute('SELECT * FROM clients ORDER BY created_at DESC').fetchall()
        conn.close()
        self.send_json_response(200, rows_to_dict_list(clients))

    def get_client(self, client_id):
        conn = get_db_connection()
        client = conn.execute('SELECT * FROM clients WHERE id = ?', (client_id,)).fetchone()
        if client:
            projects = conn.execute('SELECT * FROM projects WHERE client_id = ? ORDER BY created_at DESC',
                                    (client_id,)).fetchall()
            result = row_to_dict(client)
            result['projects'] = rows_to_dict_list(projects)
            self.send_json_response(200, result)
        else:
            self.send_json_response(404, {'error': 'Client not found'})
        conn.close()

    def create_client(self, data):
        if not data.get('name'):
            self.send_json_response(400, {'error': 'Name is required'})
            return
        conn = get_db_connection()
        cursor = conn.execute('INSERT INTO clients (name, created_at) VALUES (?, ?)',
                              (data['name'], now_iso()))
        conn.commit()
        client = conn.execute('SELECT * FROM clients WHERE id = ?', (cursor.lastrowid,)).fetchone()
        conn.close()
        self.send_json_response(201, row_to_dict(client))

    def update_client(self, client_id, data):
        conn = get_db_connection()
        conn.execute('UPDATE clients SET name = ? WHERE id = ?', (data.get('name', ''), client_id))
        conn.commit()
        client = conn.execute('SELECT * FROM clients WHERE id = ?', (client_id,)).fetchone()
        conn.close()
        if client:
            self.send_json_response(200, row_to_dict(client))
        else:
            self.send_json_response(404, {'error': 'Client not found'})

    def delete_client(self, client_id):
        conn = get_db_connection()
        projects = conn.execute('SELECT id FROM projects WHERE client_id = ?', (client_id,)).fetchall()
        for p in projects:
            conn.execute('DELETE FROM time_entry_tags WHERE time_entry_id IN '
                         '(SELECT id FROM time_entries WHERE project_id = ?)', (p['id'],))
            conn.execute('DELETE FROM time_entries WHERE project_id = ?', (p['id'],))
        conn.execute('DELETE FROM projects WHERE client_id = ?', (client_id,))
        conn.execute('DELETE FROM clients WHERE id = ?', (client_id,))
        conn.commit()
        conn.close()
        self.send_json_response(200, {'success': True})

    def get_projects(self):
        conn = get_db_connection()
        projects = conn.execute('''
            SELECT p.*, c.name as client_name 
            FROM projects p 
            LEFT JOIN clients c ON p.client_id = c.id 
            ORDER BY p.created_at DESC
        ''').fetchall()
        conn.close()
        self.send_json_response(200, rows_to_dict_list(projects))

    def get_project(self, project_id):
        conn = get_db_connection()
        project = conn.execute('''
            SELECT p.*, c.name as client_name 
            FROM projects p 
            LEFT JOIN clients c ON p.client_id = c.id 
            WHERE p.id = ?
        ''', (project_id,)).fetchone()
        if project:
            self.send_json_response(200, row_to_dict(project))
        else:
            self.send_json_response(404, {'error': 'Project not found'})
        conn.close()

    def create_project(self, data):
        if not data.get('name') or not data.get('client_id') or data.get('hourly_rate') is None:
            self.send_json_response(400, {'error': 'name, client_id and hourly_rate are required'})
            return
        conn = get_db_connection()
        cursor = conn.execute('INSERT INTO projects (client_id, name, hourly_rate, created_at) VALUES (?, ?, ?, ?)',
                              (data['client_id'], data['name'], data['hourly_rate'], now_iso()))
        conn.commit()
        project = conn.execute('''
            SELECT p.*, c.name as client_name 
            FROM projects p 
            LEFT JOIN clients c ON p.client_id = c.id 
            WHERE p.id = ?
        ''', (cursor.lastrowid,)).fetchone()
        conn.close()
        self.send_json_response(201, row_to_dict(project))

    def update_project(self, project_id, data):
        conn = get_db_connection()
        project = conn.execute('SELECT * FROM projects WHERE id = ?', (project_id,)).fetchone()
        if not project:
            conn.close()
            self.send_json_response(404, {'error': 'Project not found'})
            return
        conn.execute('UPDATE projects SET name = ?, client_id = ?, hourly_rate = ? WHERE id = ?',
                     (data.get('name', project['name']),
                      data.get('client_id', project['client_id']),
                      data.get('hourly_rate', project['hourly_rate']),
                      project_id))
        conn.commit()
        project = conn.execute('''
            SELECT p.*, c.name as client_name 
            FROM projects p 
            LEFT JOIN clients c ON p.client_id = c.id 
            WHERE p.id = ?
        ''', (project_id,)).fetchone()
        conn.close()
        self.send_json_response(200, row_to_dict(project))

    def delete_project(self, project_id):
        conn = get_db_connection()
        conn.execute('DELETE FROM time_entry_tags WHERE time_entry_id IN '
                     '(SELECT id FROM time_entries WHERE project_id = ?)', (project_id,))
        conn.execute('DELETE FROM time_entries WHERE project_id = ?', (project_id,))
        conn.execute('DELETE FROM projects WHERE id = ?', (project_id,))
        conn.commit()
        conn.close()
        self.send_json_response(200, {'success': True})

    def get_time_entries(self, params):
        conn = get_db_connection()
        query = '''
            SELECT te.*, p.name as project_name, p.hourly_rate, c.name as client_name, c.id as client_id
            FROM time_entries te
            LEFT JOIN projects p ON te.project_id = p.id
            LEFT JOIN clients c ON p.client_id = c.id
            WHERE 1=1
        '''
        args = []
        if 'project_id' in params:
            query += ' AND te.project_id = ?'
            args.append(int(params['project_id'][0]))
        if 'client_id' in params:
            query += ' AND c.id = ?'
            args.append(int(params['client_id'][0]))
        if 'start_date' in params:
            query += ' AND date(te.start_time) >= date(?)'
            args.append(params['start_date'][0])
        if 'end_date' in params:
            query += ' AND date(te.start_time) <= date(?)'
            args.append(params['end_date'][0])
        query += ' ORDER BY te.start_time DESC'
        entries = conn.execute(query, args).fetchall()
        result = rows_to_dict_list(entries)
        for entry in result:
            tags = conn.execute('''
                SELECT t.* FROM tags t
                INNER JOIN time_entry_tags tet ON t.id = tet.tag_id
                WHERE tet.time_entry_id = ?
            ''', (entry['id'],)).fetchall()
            entry['tags'] = rows_to_dict_list(tags)
        conn.close()
        self.send_json_response(200, result)

    def get_time_entry(self, entry_id):
        conn = get_db_connection()
        entry = conn.execute('''
            SELECT te.*, p.name as project_name, p.hourly_rate, c.name as client_name
            FROM time_entries te
            LEFT JOIN projects p ON te.project_id = p.id
            LEFT JOIN clients c ON p.client_id = c.id
            WHERE te.id = ?
        ''', (entry_id,)).fetchone()
        if entry:
            result = row_to_dict(entry)
            tags = conn.execute('''
                SELECT t.* FROM tags t
                INNER JOIN time_entry_tags tet ON t.id = tet.tag_id
                WHERE tet.time_entry_id = ?
            ''', (entry_id,)).fetchall()
            result['tags'] = rows_to_dict_list(tags)
            self.send_json_response(200, result)
        else:
            self.send_json_response(404, {'error': 'Time entry not found'})
        conn.close()

    def create_time_entry(self, data):
        if not data.get('project_id') or not data.get('start_time') or not data.get('end_time'):
            self.send_json_response(400, {'error': 'project_id, start_time and end_time are required'})
            return
        start = datetime.fromisoformat(data['start_time'])
        end = datetime.fromisoformat(data['end_time'])
        if end <= start:
            self.send_json_response(400, {'error': '结束时间必须晚于开始时间'})
            return
        duration = int((end - start).total_seconds())
        conn = get_db_connection()
        cursor = conn.execute('''
            INSERT INTO time_entries (project_id, start_time, end_time, description, duration_seconds, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (data['project_id'], data['start_time'], data['end_time'],
              data.get('description', ''), duration, now_iso()))
        entry_id = cursor.lastrowid
        tag_ids = data.get('tag_ids', [])
        for tag_id in tag_ids:
            conn.execute('INSERT OR IGNORE INTO time_entry_tags (time_entry_id, tag_id) VALUES (?, ?)',
                         (entry_id, tag_id))
        conn.commit()
        entry = conn.execute('SELECT * FROM time_entries WHERE id = ?', (entry_id,)).fetchone()
        conn.close()
        self.send_json_response(201, row_to_dict(entry))

    def update_time_entry(self, entry_id, data):
        conn = get_db_connection()
        entry = conn.execute('SELECT * FROM time_entries WHERE id = ?', (entry_id,)).fetchone()
        if not entry:
            conn.close()
            self.send_json_response(404, {'error': 'Time entry not found'})
            return
        start_time = data.get('start_time', entry['start_time'])
        end_time = data.get('end_time', entry['end_time'])
        duration_seconds = entry['duration_seconds']
        if start_time and end_time:
            start = datetime.fromisoformat(start_time)
            end = datetime.fromisoformat(end_time)
            if end <= start:
                conn.close()
                self.send_json_response(400, {'error': '结束时间必须晚于开始时间'})
                return
            duration_seconds = int((end - start).total_seconds())
        conn.execute('''
            UPDATE time_entries 
            SET project_id = ?, start_time = ?, end_time = ?, description = ?, duration_seconds = ?
            WHERE id = ?
        ''', (data.get('project_id', entry['project_id']),
              start_time, end_time,
              data.get('description', entry['description']),
              duration_seconds, entry_id))
        if 'tag_ids' in data:
            conn.execute('DELETE FROM time_entry_tags WHERE time_entry_id = ?', (entry_id,))
            for tag_id in data['tag_ids']:
                conn.execute('INSERT OR IGNORE INTO time_entry_tags (time_entry_id, tag_id) VALUES (?, ?)',
                             (entry_id, tag_id))
        conn.commit()
        conn.close()
        self.send_json_response(200, {'success': True})

    def delete_time_entry(self, entry_id):
        conn = get_db_connection()
        conn.execute('DELETE FROM time_entry_tags WHERE time_entry_id = ?', (entry_id,))
        conn.execute('DELETE FROM time_entries WHERE id = ?', (entry_id,))
        conn.commit()
        conn.close()
        self.send_json_response(200, {'success': True})

    def get_current_timer_session(self):
        conn = get_db_connection()
        session = conn.execute('''
            SELECT ts.*, p.name as project_name, p.hourly_rate, c.name as client_name
            FROM timer_sessions ts
            LEFT JOIN projects p ON ts.project_id = p.id
            LEFT JOIN clients c ON p.client_id = c.id
            WHERE ts.status IN ('running', 'paused')
            ORDER BY ts.created_at DESC
            LIMIT 1
        ''').fetchone()
        if session:
            result = row_to_dict(session)
            self.send_json_response(200, result)
        else:
            self.send_json_response(200, None)
        conn.close()

    def create_timer_session(self, data):
        if not data.get('project_id'):
            self.send_json_response(400, {'error': 'project_id is required'})
            return
        conn = get_db_connection()
        existing = conn.execute('SELECT id FROM timer_sessions WHERE status IN (?, ?)',
                               ('running', 'paused')).fetchone()
        if existing:
            conn.close()
            self.send_json_response(400, {'error': 'There is already an active timer session. Stop it first.'})
            return
        cursor = conn.execute('''
            INSERT INTO timer_sessions (project_id, started_at, paused_duration_seconds, status, description, created_at)
            VALUES (?, ?, 0, ?, ?, ?)
        ''', (data['project_id'], now_iso(), 'running', data.get('description', ''), now_iso()))
        session_id = cursor.lastrowid
        conn.commit()
        session = conn.execute('''
            SELECT ts.*, p.name as project_name, p.hourly_rate, c.name as client_name
            FROM timer_sessions ts
            LEFT JOIN projects p ON ts.project_id = p.id
            LEFT JOIN clients c ON p.client_id = c.id
            WHERE ts.id = ?
        ''', (session_id,)).fetchone()
        conn.close()
        self.send_json_response(201, row_to_dict(session))

    def pause_timer_session(self, data):
        conn = get_db_connection()
        session = conn.execute('SELECT * FROM timer_sessions WHERE status = ? ORDER BY created_at DESC LIMIT 1',
                               ('running',)).fetchone()
        if not session:
            conn.close()
            self.send_json_response(404, {'error': 'No running timer session'})
            return
        now = datetime.now()
        started_at = datetime.fromisoformat(session['started_at'])
        current_duration = int((now - started_at).total_seconds())
        total_paused = (session['paused_duration_seconds'] or 0) + current_duration
        conn.execute('''
            UPDATE timer_sessions 
            SET status = ?, paused_duration_seconds = ?
            WHERE id = ?
        ''', ('paused', total_paused, session['id']))
        conn.commit()
        session = conn.execute('''
            SELECT ts.*, p.name as project_name, p.hourly_rate, c.name as client_name
            FROM timer_sessions ts
            LEFT JOIN projects p ON ts.project_id = p.id
            LEFT JOIN clients c ON p.client_id = c.id
            WHERE ts.id = ?
        ''', (session['id'],)).fetchone()
        conn.close()
        self.send_json_response(200, row_to_dict(session))

    def resume_timer_session(self, data):
        conn = get_db_connection()
        session = conn.execute('SELECT * FROM timer_sessions WHERE status = ? ORDER BY created_at DESC LIMIT 1',
                               ('paused',)).fetchone()
        if not session:
            conn.close()
            self.send_json_response(404, {'error': 'No paused timer session'})
            return
        conn.execute('''
            UPDATE timer_sessions 
            SET status = ?, started_at = ?
            WHERE id = ?
        ''', ('running', now_iso(), session['id']))
        conn.commit()
        session = conn.execute('''
            SELECT ts.*, p.name as project_name, p.hourly_rate, c.name as client_name
            FROM timer_sessions ts
            LEFT JOIN projects p ON ts.project_id = p.id
            LEFT JOIN clients c ON p.client_id = c.id
            WHERE ts.id = ?
        ''', (session['id'],)).fetchone()
        conn.close()
        self.send_json_response(200, row_to_dict(session))

    def stop_timer_session(self, data):
        conn = get_db_connection()
        session = conn.execute('SELECT * FROM timer_sessions WHERE status IN (?, ?) ORDER BY created_at DESC LIMIT 1',
                               ('running', 'paused')).fetchone()
        if not session:
            conn.close()
            self.send_json_response(404, {'error': 'No active timer session'})
            return
        now = datetime.now()
        started_at = datetime.fromisoformat(session['started_at'])
        current_duration = 0
        if session['status'] == 'running':
            current_duration = int((now - started_at).total_seconds())
        total_seconds = (session['paused_duration_seconds'] or 0) + current_duration
        start_time = session['started_at']
        end_time = now.isoformat()
        cursor = conn.execute('''
            INSERT INTO time_entries (project_id, start_time, end_time, description, duration_seconds, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (session['project_id'], start_time, end_time,
              data.get('description', session['description'] or ''), total_seconds, now_iso()))
        entry_id = cursor.lastrowid
        tag_ids = data.get('tag_ids', [])
        for tag_id in tag_ids:
            conn.execute('INSERT OR IGNORE INTO time_entry_tags (time_entry_id, tag_id) VALUES (?, ?)',
                         (entry_id, tag_id))
        conn.execute('DELETE FROM timer_sessions WHERE id = ?', (session['id'],))
        conn.commit()
        entry = conn.execute('''
            SELECT te.*, p.name as project_name, p.hourly_rate, c.name as client_name
            FROM time_entries te
            LEFT JOIN projects p ON te.project_id = p.id
            LEFT JOIN clients c ON p.client_id = c.id
            WHERE te.id = ?
        ''', (entry_id,)).fetchone()
        conn.close()
        self.send_json_response(200, row_to_dict(entry))

    def update_timer_session(self, session_id, data):
        conn = get_db_connection()
        session = conn.execute('SELECT * FROM timer_sessions WHERE id = ?', (session_id,)).fetchone()
        if not session:
            conn.close()
            self.send_json_response(404, {'error': 'Timer session not found'})
            return
        conn.execute('''
            UPDATE timer_sessions 
            SET project_id = ?, description = ?
            WHERE id = ?
        ''', (data.get('project_id', session['project_id']),
              data.get('description', session['description']),
              session_id))
        conn.commit()
        session = conn.execute('''
            SELECT ts.*, p.name as project_name, p.hourly_rate, c.name as client_name
            FROM timer_sessions ts
            LEFT JOIN projects p ON ts.project_id = p.id
            LEFT JOIN clients c ON p.client_id = c.id
            WHERE ts.id = ?
        ''', (session_id,)).fetchone()
        conn.close()
        self.send_json_response(200, row_to_dict(session))

    def get_running_timer(self):
        conn = get_db_connection()
        session = conn.execute('''
            SELECT ts.*, p.name as project_name, p.hourly_rate, c.name as client_name
            FROM timer_sessions ts
            LEFT JOIN projects p ON ts.project_id = p.id
            LEFT JOIN clients c ON p.client_id = c.id
            WHERE ts.status = 'running'
            ORDER BY ts.created_at DESC
            LIMIT 1
        ''').fetchone()
        if session:
            result = row_to_dict(session)
            result['start_time'] = session['started_at']
            result['end_time'] = None
            result['duration_seconds'] = session['paused_duration_seconds']
            self.send_json_response(200, result)
        else:
            self.send_json_response(200, None)
        conn.close()

    def start_timer(self, data):
        return self.create_timer_session(data)

    def pause_timer(self, data):
        return self.pause_timer_session(data)

    def resume_timer(self, data):
        return self.resume_timer_session(data)

    def stop_timer(self, data):
        return self.stop_timer_session(data)

    def delete_timer_session(self, session_id):
        conn = get_db_connection()
        conn.execute('DELETE FROM timer_sessions WHERE id = ?', (session_id,))
        conn.commit()
        conn.close()
        self.send_json_response(200, {'success': True})

    def add_tag_to_entry(self, entry_id, data):
        tag_id = data.get('tag_id')
        if not tag_id:
            self.send_json_response(400, {'error': 'tag_id is required'})
            return
        conn = get_db_connection()
        conn.execute('INSERT OR IGNORE INTO time_entry_tags (time_entry_id, tag_id) VALUES (?, ?)',
                     (entry_id, tag_id))
        conn.commit()
        conn.close()
        self.send_json_response(200, {'success': True})

    def remove_tag_from_entry(self, entry_id, tag_id):
        conn = get_db_connection()
        conn.execute('DELETE FROM time_entry_tags WHERE time_entry_id = ? AND tag_id = ?',
                     (entry_id, tag_id))
        conn.commit()
        conn.close()
        self.send_json_response(200, {'success': True})

    def get_tags(self):
        conn = get_db_connection()
        tags = conn.execute('SELECT * FROM tags ORDER BY created_at DESC').fetchall()
        conn.close()
        self.send_json_response(200, rows_to_dict_list(tags))

    def get_tag(self, tag_id):
        conn = get_db_connection()
        tag = conn.execute('SELECT * FROM tags WHERE id = ?', (tag_id,)).fetchone()
        conn.close()
        if tag:
            self.send_json_response(200, row_to_dict(tag))
        else:
            self.send_json_response(404, {'error': 'Tag not found'})

    def create_tag(self, data):
        if not data.get('name'):
            self.send_json_response(400, {'error': 'name is required'})
            return
        conn = get_db_connection()
        try:
            cursor = conn.execute('INSERT INTO tags (name, color, created_at) VALUES (?, ?, ?)',
                                  (data['name'], data.get('color', '#3b82f6'), now_iso()))
            conn.commit()
            tag = conn.execute('SELECT * FROM tags WHERE id = ?', (cursor.lastrowid,)).fetchone()
            self.send_json_response(201, row_to_dict(tag))
        except sqlite3.IntegrityError:
            self.send_json_response(400, {'error': 'Tag name already exists'})
        conn.close()

    def update_tag(self, tag_id, data):
        conn = get_db_connection()
        conn.execute('UPDATE tags SET name = ?, color = ? WHERE id = ?',
                     (data.get('name', ''), data.get('color', '#3b82f6'), tag_id))
        conn.commit()
        tag = conn.execute('SELECT * FROM tags WHERE id = ?', (tag_id,)).fetchone()
        conn.close()
        if tag:
            self.send_json_response(200, row_to_dict(tag))
        else:
            self.send_json_response(404, {'error': 'Tag not found'})

    def delete_tag(self, tag_id):
        conn = get_db_connection()
        conn.execute('DELETE FROM time_entry_tags WHERE tag_id = ?', (tag_id,))
        conn.execute('DELETE FROM tags WHERE id = ?', (tag_id,))
        conn.commit()
        conn.close()
        self.send_json_response(200, {'success': True})

    def _get_time_grouped(self, start_date, end_date, group_by):
        conn = get_db_connection()
        query = f'''
            SELECT 
                {group_by} as period,
                te.project_id,
                p.name as project_name,
                p.client_id,
                c.name as client_name,
                SUM(te.duration_seconds) as total_seconds
            FROM time_entries te
            LEFT JOIN projects p ON te.project_id = p.id
            LEFT JOIN clients c ON p.client_id = c.id
            WHERE te.end_time IS NOT NULL
                AND date(te.start_time) >= date(?)
                AND date(te.start_time) <= date(?)
            GROUP BY period, te.project_id
            ORDER BY period DESC, total_seconds DESC
        '''
        entries = conn.execute(query, (start_date, end_date)).fetchall()
        conn.close()
        return rows_to_dict_list(entries)

    def get_daily_report(self, params):
        date = params.get('date', [datetime.now().strftime('%Y-%m-%d')])[0]
        dt = datetime.strptime(date, '%Y-%m-%d')
        start = dt.strftime('%Y-%m-%d')
        end = dt.strftime('%Y-%m-%d')
        result = self._get_time_grouped(start, end, "date(te.start_time)")
        self.send_json_response(200, {'date': date, 'data': result})

    def get_weekly_report(self, params):
        date = params.get('date', [datetime.now().strftime('%Y-%m-%d')])[0]
        dt = datetime.strptime(date, '%Y-%m-%d')
        start = dt - timedelta(days=dt.weekday())
        end = start + timedelta(days=6)
        result = self._get_time_grouped(start.strftime('%Y-%m-%d'),
                                        end.strftime('%Y-%m-%d'),
                                        "date(te.start_time)")
        self.send_json_response(200, {
            'week_start': start.strftime('%Y-%m-%d'),
            'week_end': end.strftime('%Y-%m-%d'),
            'data': result
        })

    def get_monthly_report(self, params):
        date = params.get('date', [datetime.now().strftime('%Y-%m-%d')])[0]
        dt = datetime.strptime(date, '%Y-%m-%d')
        start = dt.replace(day=1)
        if dt.month == 12:
            end = dt.replace(year=dt.year + 1, month=1, day=1) - timedelta(days=1)
        else:
            end = dt.replace(month=dt.month + 1, day=1) - timedelta(days=1)
        result = self._get_time_grouped(start.strftime('%Y-%m-%d'),
                                        end.strftime('%Y-%m-%d'),
                                        "strftime('%Y-%m-%d', te.start_time, 'weekday 0', '-6 days')")
        self.send_json_response(200, {
            'month': dt.strftime('%Y-%m'),
            'month_start': start.strftime('%Y-%m-%d'),
            'month_end': end.strftime('%Y-%m-%d'),
            'data': result
        })

    def generate_bill(self, params):
        client_id = params.get('client_id', [None])[0]
        start_date = params.get('start_date', [None])[0]
        end_date = params.get('end_date', [None])[0]
        if not client_id or not start_date or not end_date:
            self.send_json_response(400, {'error': 'client_id, start_date and end_date are required'})
            return
        conn = get_db_connection()
        client = conn.execute('SELECT * FROM clients WHERE id = ?', (int(client_id),)).fetchone()
        if not client:
            conn.close()
            self.send_json_response(404, {'error': 'Client not found'})
            return
        entries = conn.execute('''
            SELECT te.*, p.name as project_name, p.hourly_rate
            FROM time_entries te
            LEFT JOIN projects p ON te.project_id = p.id
            WHERE p.client_id = ?
                AND te.end_time IS NOT NULL
                AND date(te.start_time) >= date(?)
                AND date(te.start_time) <= date(?)
            ORDER BY te.start_time ASC
        ''', (int(client_id), start_date, end_date)).fetchall()
        entries_list = rows_to_dict_list(entries)
        for entry in entries_list:
            tags = conn.execute('''
                SELECT t.* FROM tags t
                INNER JOIN time_entry_tags tet ON t.id = tet.tag_id
                WHERE tet.time_entry_id = ?
            ''', (entry['id'],)).fetchall()
            entry['tags'] = rows_to_dict_list(tags)
        project_totals = {}
        total_seconds = 0
        total_amount = 0
        for entry in entries_list:
            duration = entry['duration_seconds'] or 0
            hourly_rate = entry['hourly_rate'] or 0
            amount = duration * hourly_rate // 3600
            entry['amount'] = amount
            pid = entry['project_id']
            if pid not in project_totals:
                project_totals[pid] = {
                    'project_id': pid,
                    'project_name': entry['project_name'],
                    'hourly_rate': hourly_rate,
                    'total_seconds': 0,
                    'total_amount': 0
                }
            project_totals[pid]['total_seconds'] += duration
            project_totals[pid]['total_amount'] += amount
            total_seconds += duration
            total_amount += amount
        total_amount = 0
        for pt in project_totals.values():
            pt['total_hours'] = pt['total_seconds'] / 3600.0
            pt['total_amount'] = pt['total_seconds'] * pt['hourly_rate'] // 3600
            total_amount += pt['total_amount']
        conn.close()
        self.send_json_response(200, {
            'client': row_to_dict(client),
            'start_date': start_date,
            'end_date': end_date,
            'entries': entries_list,
            'project_totals': list(project_totals.values()),
            'total_seconds': total_seconds,
            'total_hours': total_seconds / 3600.0,
            'total_amount': total_amount
        })

    def export_bill(self, params):
        client_id = params.get('client_id', [None])[0]
        start_date = params.get('start_date', [None])[0]
        end_date = params.get('end_date', [None])[0]
        format_type = params.get('format', ['text'])[0]
        if not client_id or not start_date or not end_date:
            self.send_json_response(400, {'error': 'client_id, start_date and end_date are required'})
            return
        conn = get_db_connection()
        client = conn.execute('SELECT * FROM clients WHERE id = ?', (int(client_id),)).fetchone()
        if not client:
            conn.close()
            self.send_json_response(404, {'error': 'Client not found'})
            return
        entries = conn.execute('''
            SELECT te.*, p.name as project_name, p.hourly_rate
            FROM time_entries te
            LEFT JOIN projects p ON te.project_id = p.id
            WHERE p.client_id = ?
                AND te.end_time IS NOT NULL
                AND date(te.start_time) >= date(?)
                AND date(te.start_time) <= date(?)
            ORDER BY te.start_time ASC
        ''', (int(client_id), start_date, end_date)).fetchall()
        entries_list = rows_to_dict_list(entries)
        for entry in entries_list:
            tags = conn.execute('''
                SELECT t.* FROM tags t
                INNER JOIN time_entry_tags tet ON t.id = tet.tag_id
                WHERE tet.time_entry_id = ?
            ''', (entry['id'],)).fetchall()
            entry['tags'] = rows_to_dict_list(tags)
        project_totals = {}
        total_seconds = 0
        total_amount = 0
        for entry in entries_list:
            duration = entry['duration_seconds'] or 0
            hourly_rate = entry['hourly_rate'] or 0
            amount = duration * hourly_rate // 3600
            entry['amount'] = amount
            pid = entry['project_id']
            if pid not in project_totals:
                project_totals[pid] = {
                    'project_name': entry['project_name'],
                    'hourly_rate': hourly_rate,
                    'total_seconds': 0,
                    'total_amount': 0
                }
            project_totals[pid]['total_seconds'] += duration
            total_seconds += duration
        for pt in project_totals.values():
            pt['total_amount'] = pt['total_seconds'] * pt['hourly_rate'] // 3600
            total_amount += pt['total_amount']
        conn.close()

        def format_duration(seconds):
            h = seconds // 3600
            m = (seconds % 3600) // 60
            return f"{h}h{m:02d}m"

        def format_money(fen):
            yuan = fen // 100
            jiao = (fen % 100) // 10
            fen_remain = fen % 10
            return f"{yuan}.{jiao}{fen_remain}"

        if format_type == 'html':
            html = f'''<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>账单 - {client['name']}</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, sans-serif; max-width: 900px; margin: 40px auto; padding: 0 20px; color: #111; }}
        h1 {{ color: #111; border-bottom: 2px solid #333; padding-bottom: 10px; }}
        .info {{ margin: 20px 0; }}
        .info p {{ margin: 5px 0; }}
        table {{ width: 100%; border-collapse: collapse; margin: 20px 0; }}
        th, td {{ border: 1px solid #ddd; padding: 10px; text-align: left; }}
        th {{ background-color: #f5f5f5; }}
        .amount {{ text-align: right; }}
        .total-row {{ font-weight: bold; background-color: #f9f9f9; }}
        .tag {{ display: inline-block; padding: 2px 8px; border-radius: 4px; font-size: 12px; margin-right: 4px; }}
        .summary {{ margin-top: 30px; padding: 20px; background: #f9f9f9; border-radius: 8px; }}
        .summary h3 {{ margin-top: 0; }}
    </style>
</head>
<body>
    <h1>账单</h1>
    <div class="info">
        <p><strong>客户:</strong> {client['name']}</p>
        <p><strong>时间范围:</strong> {start_date} 至 {end_date}</p>
        <p><strong>生成日期:</strong> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
    </div>
    <h2>时间条目</h2>
    <table>
        <tr>
            <th>日期</th>
            <th>项目</th>
            <th>开始</th>
            <th>结束</th>
            <th>时长</th>
            <th>描述</th>
            <th>标签</th>
            <th class="amount">金额</th>
        </tr>
'''
            for entry in entries_list:
                start = datetime.fromisoformat(entry['start_time'])
                end = datetime.fromisoformat(entry['end_time']) if entry['end_time'] else ''
                tags_html = ''.join(
                    f'<span class="tag" style="background-color:{t["color"]}; color:white;">{t["name"]}</span>'
                    for t in entry['tags']
                )
                html += f'''        <tr>
            <td>{start.strftime('%Y-%m-%d')}</td>
            <td>{entry['project_name']}</td>
            <td>{start.strftime('%H:%M')}</td>
            <td>{end.strftime('%H:%M') if end else ''}</td>
            <td>{format_duration(entry['duration_seconds'] or 0)}</td>
            <td>{entry['description'] or ''}</td>
            <td>{tags_html}</td>
            <td class="amount">¥{format_money(entry['amount'])}</td>
        </tr>
'''
            html += '''    </table>
    <h2>按项目汇总</h2>
    <table>
        <tr>
            <th>项目</th>
            <th>时薪</th>
            <th>总时长</th>
            <th class="amount">总金额</th>
        </tr>
'''
            for pt in project_totals.values():
                html += f'''        <tr>
            <td>{pt['project_name']}</td>
            <td>¥{format_money(pt['hourly_rate'])}/小时</td>
            <td>{format_duration(pt['total_seconds'])}</td>
            <td class="amount">¥{format_money(pt['total_amount'])}</td>
        </tr>
'''
            html += f'''        <tr class="total-row">
            <td colspan="3">总计</td>
            <td class="amount">¥{format_money(total_amount)}</td>
        </tr>
    </table>
    <div class="summary">
        <h3>总计</h3>
        <p>总时长: {format_duration(total_seconds)}</p>
        <p>总金额: <strong>¥{format_money(total_amount)}</strong></p>
    </div>
</body>
</html>'''
            self.send_text_response(200, html, 'text/html; charset=utf-8')
        else:
            lines = []
            lines.append('=' * 60)
            lines.append('账 单')
            lines.append('=' * 60)
            lines.append(f'客户: {client["name"]}')
            lines.append(f'时间范围: {start_date} 至 {end_date}')
            lines.append(f'生成日期: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}')
            lines.append('')
            lines.append('-' * 60)
            lines.append('时间条目')
            lines.append('-' * 60)
            lines.append(f'{"日期":<12}{"项目":<15}{"开始":<6}{"结束":<6}{"时长":<8}{"金额":>10}  描述')
            for entry in entries_list:
                start = datetime.fromisoformat(entry['start_time'])
                end = datetime.fromisoformat(entry['end_time']) if entry['end_time'] else ''
                tags_str = ' '.join(f'[{t["name"]}]' for t in entry['tags'])
                desc = f"{entry['description'] or ''} {tags_str}".strip()
                lines.append(f'{start.strftime("%Y-%m-%d"):<12}'
                             f'{entry["project_name"][:14]:<15}'
                             f'{start.strftime("%H:%M"):<6}'
                             f'{end.strftime("%H:%M") if end else "":<6}'
                             f'{format_duration(entry["duration_seconds"] or 0):<8}'
                             f'¥{format_money(entry["amount"]):>10}  {desc}')
            lines.append('')
            lines.append('-' * 60)
            lines.append('按项目汇总')
            lines.append('-' * 60)
            for pt in project_totals.values():
                lines.append(f'{pt["project_name"]}: '
                             f'{format_duration(pt["total_seconds"])} '
                             f'@ ¥{format_money(pt["hourly_rate"])}/小时 = '
                             f'¥{format_money(pt["total_amount"])}')
            lines.append('')
            lines.append('=' * 60)
            lines.append(f'总时长: {format_duration(total_seconds)}')
            lines.append(f'总金额: ¥{format_money(total_amount)}')
            lines.append('=' * 60)
            content = '\n'.join(lines)
            self.send_text_response(200, content, 'text/plain; charset=utf-8')

    def log_message(self, format, *args):
        pass


def main():
    init_db()
    server = HTTPServer(('localhost', 8080), RequestHandler)
    print('Time Tracker Server running at http://localhost:8080')
    print('Press Ctrl+C to stop')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\nServer stopped')
        server.server_close()


if __name__ == '__main__':
    main()
