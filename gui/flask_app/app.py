#!/usr/bin/env python3
"""
OpenDVM Flask API – replaces api.php, save_config.php, ysf_command.php.
Serves the static HTML/JS/CSS dashboard and setup pages alongside
all JSON API endpoints that the frontend consumes.
"""

import os
import re
import socket
import hmac
from datetime import datetime

import pymysql
import pymysql.cursors
import requests
from flask import Flask, request, jsonify, send_from_directory, abort

# ---------------------------------------------------------------------------
# App & config
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
HTML_DIR = os.path.join(BASE_DIR, '..', 'html')

app = Flask(__name__, static_folder=None)  # we serve statics ourselves

CONFIG_PASSWORD = 'setuppassword'

# ---------------------------------------------------------------------------
# Database helper
# ---------------------------------------------------------------------------
def get_db():
    """Return a fresh PyMySQL connection via Unix socket."""
    return pymysql.connect(
        unix_socket='/run/mysqld/mysqld.sock',
        user='www-data',
        password='',
        database='mmdvmdb',
        charset='utf8mb4',
        cursorclass=pymysql.cursors.DictCursor,
    )


# ---------------------------------------------------------------------------
# Callsign → country code (ISO-3166 alpha-2)
# ---------------------------------------------------------------------------
# Order matters: longer prefixes MUST come first so the greedy match works.
_PREFIX_MAP = [
    # --- Antarctica & territories ---
    ('RI1A', 'AQ'), ('LU1Z', 'AQ'), ('VP2E', 'AI'), ('VP2M', 'MS'),
    ('VP2V', 'VG'), ('CE9', 'AQ'), ('DP1', 'AQ'), ('KC4', 'AQ'),
    ('VK0', 'AQ'), ('ZL5', 'AQ'), ('ZS7', 'AQ'),
    # --- Long prefixes (3+ chars) ---
    ('KH6', 'US'), ('WH6', 'US'), ('KH7', 'US'), ('KH8', 'AS'),
    ('KH9', 'UM'), ('KP4', 'PR'), ('KP2', 'VI'), ('NP4', 'PR'),
    ('WP4', 'PR'), ('HB9', 'CH'), ('HB3', 'CH'), ('HB0', 'LI'),
    ('OH0', 'AX'), ('UA2', 'RU'), ('UA3', 'RU'), ('UA1', 'RU'),
    ('IS0', 'IT'), ('CT9', 'PT'), ('EA8', 'ES'), ('HC8', 'EC'),
    ('PJ2', 'CW'), ('PJ4', 'BQ'), ('PJ5', 'BQ'), ('PJ7', 'BQ'),
    ('9M2', 'MY'), ('9M6', 'MY'), ('9M8', 'MY'),
    ('3D2', 'FJ'), ('T30', 'KI'), ('T31', 'KI'), ('T32', 'KI'),
    ('T33', 'KI'), ('ZK1', 'CK'), ('ZK3', 'TK'),
    ('ZD7', 'SH'), ('ZD8', 'SH'), ('ZD9', 'SH'),
    ('H40', 'SB'), ('H44', 'SB'),
    ('VP8', 'FK'), ('VP5', 'TC'), ('VP6', 'PN'), ('VP9', 'BM'),
    # --- 2-char prefixes ---
    ('DL', 'DE'), ('DA', 'DE'), ('DB', 'DE'), ('DC', 'DE'), ('DD', 'DE'),
    ('DE', 'DE'), ('DF', 'DE'), ('DG', 'DE'), ('DH', 'DE'), ('DJ', 'DE'),
    ('DK', 'DE'), ('DM', 'DE'), ('DN', 'DE'), ('DO', 'DE'),
    ('OE', 'AT'), ('OK', 'CZ'), ('OM', 'SK'), ('HA', 'HU'), ('SP', 'PL'),
    ('S5', 'SI'), ('9A', 'HR'), ('YU', 'RS'), ('YT', 'RS'), ('YL', 'LV'),
    ('ES', 'EE'), ('LY', 'LT'),
    ('OH', 'FI'), ('OF', 'FI'), ('OG', 'FI'), ('OJ', 'FI'),
    ('SM', 'SE'), ('7S', 'SE'), ('SB', 'SE'), ('SI', 'SE'), ('SL', 'SE'),
    ('LA', 'NO'), ('LB', 'NO'), ('LC', 'NO'), ('LD', 'NO'), ('LG', 'NO'),
    ('LH', 'NO'), ('LI', 'NO'), ('LN', 'NO'),
    ('OZ', 'DK'), ('OV', 'DK'), ('5P', 'DK'), ('5Q', 'DK'),
    ('OY', 'FO'), ('OX', 'GL'), ('TF', 'IS'),
    ('EI', 'IE'), ('PA', 'NL'), ('ON', 'BE'), ('LX', 'LU'),
    ('TM', 'FR'), ('TK', 'FR'),
    ('EA', 'ES'), ('EB', 'ES'), ('EC', 'ES'), ('ED', 'ES'), ('EE', 'ES'),
    ('EF', 'ES'), ('EG', 'ES'), ('EH', 'ES'),
    ('CT', 'PT'), ('CU', 'PT'),
    ('IS', 'IT'), ('IZ', 'IT'), ('IN', 'IT'), ('IW', 'IT'), ('IV', 'IT'),
    ('SV', 'GR'), ('SW', 'GR'), ('SX', 'GR'), ('SY', 'GR'),
    ('YO', 'RO'), ('YR', 'RO'), ('LZ', 'BG'), ('E7', 'BA'), ('Z3', 'MK'),
    ('9H', 'MT'), ('ER', 'MD'),
    ('R2', 'RU'), ('R3', 'RU'), ('R1', 'RU'),
    ('UA', 'RU'), ('UB', 'RU'), ('UC', 'RU'), ('UD', 'RU'), ('UE', 'RU'),
    ('UF', 'RU'), ('UG', 'RU'), ('UH', 'RU'), ('UI', 'RU'),
    ('US', 'UA'), ('UR', 'UA'), ('UT', 'UA'), ('UU', 'UA'), ('UV', 'UA'),
    ('UW', 'UA'), ('UX', 'UA'), ('UY', 'UA'), ('UZ', 'UA'),
    ('TA', 'TR'), ('TC', 'TR'), ('CN', 'MA'),
    # --- UK ---
    ('2E', 'GB'), ('GM', 'GB'), ('GW', 'GB'), ('GI', 'GB'), ('GD', 'GB'),
    ('GU', 'GB'), ('GH', 'GB'), ('GT', 'GB'), ('MB', 'GB'), ('GB', 'GB'),
    # --- North America ---
    ('KL', 'US'),
    ('AA', 'US'), ('AB', 'US'), ('AC', 'US'), ('AD', 'US'), ('AE', 'US'),
    ('AF', 'US'), ('AG', 'US'), ('AI', 'US'), ('AJ', 'US'), ('AK', 'US'),
    ('VE', 'CA'), ('VA', 'CA'), ('VY', 'CA'), ('VO', 'CA'), ('CY', 'CA'),
    ('CZ', 'CA'), ('CG', 'CA'),
    # --- Central & South America ---
    ('HC', 'EC'), ('HD', 'EC'), ('OA', 'PE'), ('OB', 'PE'), ('TI', 'CR'),
    ('TE', 'CR'), ('TG', 'GT'), ('YN', 'NI'), ('YS', 'SV'), ('HP', 'PA'),
    ('HO', 'PA'), ('HH', 'HT'), ('HI', 'DO'), ('CP', 'BO'),
    ('CE', 'CL'), ('CA', 'CL'), ('CB', 'CL'), ('CC', 'CL'), ('CD', 'CL'),
    ('3G', 'CL'),
    ('CX', 'UY'), ('LU', 'AR'), ('LW', 'AR'), ('LR', 'AR'), ('LS', 'AR'),
    ('LT', 'AR'), ('LV', 'AR'),
    ('PU', 'BR'), ('PY', 'BR'), ('PP', 'BR'), ('PQ', 'BR'), ('PR', 'BR'),
    ('PZ', 'SR'),
    # --- Caribbean ---
    ('J3', 'GD'), ('J7', 'DM'), ('J8', 'VC'), ('9Y', 'TT'), ('9Z', 'TT'),
    ('ZF', 'KY'), ('CM', 'CU'), ('CO', 'CU'), ('T4', 'CU'), ('C6', 'BS'),
    ('PJ', 'BQ'),
    # --- Africa ---
    ('ZS', 'ZA'), ('ZR', 'ZA'), ('ZU', 'ZA'), ('5R', 'MG'), ('5T', 'MR'),
    ('5U', 'NE'), ('5V', 'TG'), ('5X', 'UG'), ('5Z', 'KE'), ('6O', 'SO'),
    ('6V', 'SN'), ('6W', 'SN'), ('7O', 'YE'), ('7P', 'LS'), ('7Q', 'MW'),
    ('7X', 'DZ'), ('9G', 'GH'), ('9J', 'ZM'), ('9L', 'SL'), ('9Q', 'CD'),
    ('9U', 'BI'), ('9X', 'RW'), ('D2', 'AO'), ('D4', 'CV'), ('D6', 'KM'),
    ('EL', 'LR'), ('ET', 'ET'), ('S7', 'SC'), ('ST', 'SD'), ('SU', 'EG'),
    ('TJ', 'CM'), ('TN', 'CG'), ('TR', 'GA'), ('TT', 'CD'), ('TZ', 'ML'),
    ('V5', 'NA'),
    # --- Middle East ---
    ('4X', 'IL'), ('4Z', 'IL'), ('5B', 'CY'), ('C4', 'CY'), ('H2', 'CY'),
    ('E3', 'ER'), ('EK', 'AM'), ('EP', 'IR'), ('EQ', 'IR'),
    ('HZ', 'SA'), ('7Z', 'SA'), ('8Z', 'SA'),
    ('A4', 'OM'), ('A6', 'AE'), ('A7', 'QA'), ('A9', 'BH'),
    ('AP', 'PK'), ('YA', 'AF'), ('T6', 'AF'), ('YK', 'SY'), ('YI', 'IQ'),
    ('9K', 'KW'),
    # --- Asia ---
    ('VU', 'IN'), ('VT', 'IN'), ('AT', 'IN'), ('8T', 'IN'), ('8Q', 'MV'),
    ('9N', 'NP'), ('EY', 'TJ'), ('EX', 'KG'), ('EZ', 'TM'),
    ('HL', 'KR'), ('DS', 'KR'), ('DT', 'KR'),
    ('JA', 'JP'), ('JE', 'JP'), ('JF', 'JP'), ('JG', 'JP'), ('JH', 'JP'),
    ('JI', 'JP'), ('JJ', 'JP'), ('JK', 'JP'), ('JL', 'JP'), ('JM', 'JP'),
    ('JN', 'JP'), ('JO', 'JP'), ('JR', 'JP'),
    ('BV', 'TW'), ('BX', 'TW'),
    ('BY', 'CN'), ('BD', 'CN'), ('BG', 'CN'), ('BH', 'CN'), ('BL', 'CN'),
    ('BM', 'CN'), ('BN', 'CN'), ('BT', 'CN'),
    ('HS', 'TH'), ('E2', 'TH'),
    ('9M', 'MY'), ('9W', 'MY'), ('9V', 'SG'),
    ('YB', 'ID'), ('YC', 'ID'), ('YE', 'ID'),
    ('PK', 'ID'), ('PL', 'ID'), ('PM', 'ID'), ('PN', 'ID'),
    ('VR', 'HK'),
    ('DU', 'PH'), ('DV', 'PH'), ('DW', 'PH'), ('DX', 'PH'),
    ('DY', 'PH'), ('DZ', 'PH'),
    # --- Oceania ---
    ('VK', 'AU'), ('AX', 'AU'), ('VI', 'AU'),
    ('ZL', 'NZ'), ('A3', 'TO'), ('E5', 'CK'),
    ('5W', 'WS'), ('YJ', 'VU'), ('P2', 'PG'), ('C2', 'NR'), ('T2', 'TV'),
    ('A2', 'BW'), ('FK', 'NC'), ('FO', 'PF'), ('FW', 'WF'),
    # --- Special calls ---
    ('AM', 'ES'), ('AN', 'ES'), ('AO', 'ES'),
    ('EM', 'UA'), ('EN', 'UA'), ('EO', 'UA'),
    # --- Single-char prefixes (must be last) ---
    ('F', 'FR'), ('I', 'IT'), ('G', 'GB'), ('M', 'GB'),
    ('K', 'US'), ('N', 'US'), ('W', 'US'),
]


def prefix_to_country(callsign):
    """Return ISO-3166 alpha-2 country code for a callsign, or None."""
    if not callsign:
        return None
    call = callsign.upper().strip()
    if not call:
        return None
    for pfx, cc in _PREFIX_MAP:
        if call.startswith(pfx):
            return cc
    return None


# ---------------------------------------------------------------------------
# BrandMeister API helpers
# ---------------------------------------------------------------------------
BM_BASE = 'https://api.brandmeister.network'


def bm_api_get_raw(endpoint, token, timeout=8, allow_non2xx=False):
    """Low-level BM GET; returns dict with 'code' and 'json'."""
    url = f'{BM_BASE}{endpoint}'
    headers = {
        'Authorization': f'Bearer {token.strip()}',
        'Accept': 'application/json',
    }
    try:
        r = requests.get(url, headers=headers, timeout=timeout)
    except requests.RequestException as exc:
        raise RuntimeError(f'BM request error: {exc}') from exc
    code = r.status_code
    if not allow_non2xx and not (200 <= code < 300):
        raise RuntimeError(f'BM HTTP {code}')
    try:
        data = r.json()
    except ValueError:
        data = None
    return {'code': code, 'json': data}


# ---------------------------------------------------------------------------
# Host-file parsing (D-Star / P25 / NXDN reflector lists)
# ---------------------------------------------------------------------------
def parse_host_files():
    """Parse reflector/talkgroup host files; returns dict keyed by protocol."""
    host_files = {
        'DCS':    '/usr/local/etc/DCS_Hosts.txt',
        'DExtra': '/usr/local/etc/DExtra_Hosts.txt',
        'DPlus':  '/usr/local/etc/DPlus_Hosts.txt',
        'XLX':    '/usr/local/etc/XLXHosts.txt',
        'P25':    '/usr/local/etc/P25Hosts.txt',
        'NXDN':   '/usr/local/etc/NXDNHosts.txt',
    }
    numeric_protos = {'P25', 'NXDN'}
    result = {}

    for proto, path in host_files.items():
        entries = []
        if os.path.isfile(path) and os.access(path, os.R_OK):
            last_comment = ''
            with open(path, encoding='utf-8', errors='replace') as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    if line.startswith('#'):
                        c = line.lstrip('# ')
                        if c:
                            last_comment = c
                        continue
                    parts = line.split(None, 2)
                    if not parts:
                        continue
                    if proto in numeric_protos:
                        tg_id = parts[0]
                        label = last_comment or f'TG {tg_id}'
                        if not any(e['id'] == tg_id for e in entries):
                            entries.append({'id': tg_id, 'label': label})
                    else:
                        name = parts[0].upper()
                        if name not in entries:
                            entries.append(name)
                    last_comment = ''
            if proto in numeric_protos:
                entries.sort(key=lambda e: int(e['id']) if e['id'].isdigit() else 0)
            else:
                entries.sort()
        result[proto] = entries

    # ircddbgateway protocol-enable flags
    ircddb_conf = '/etc/ircddbgateway'
    flags = {
        'dcsEnabled': '0',
        'dextraEnabled': '0',
        'dplusEnabled': '0',
        'xlxEnabled': '0',
    }
    if os.path.isfile(ircddb_conf) and os.access(ircddb_conf, os.R_OK):
        with open(ircddb_conf, encoding='utf-8', errors='replace') as fh:
            for line in fh:
                line = line.strip()
                if '=' not in line:
                    continue
                key, val = line.split('=', 1)
                key = key.strip()
                if key in flags:
                    flags[key] = val.strip()
    result['flags'] = flags
    return result


# ---------------------------------------------------------------------------
# Static files (HTML, JS, CSS)
# ---------------------------------------------------------------------------
@app.route('/')
def index():
    return send_from_directory(HTML_DIR, 'index.html')


@app.route('/setup.html')
def setup():
    return send_from_directory(HTML_DIR, 'setup.html')


@app.route('/js/<path:filename>')
def serve_js(filename):
    return send_from_directory(os.path.join(HTML_DIR, 'js'), filename)


@app.route('/css/<path:filename>')
def serve_css(filename):
    return send_from_directory(os.path.join(HTML_DIR, 'css'), filename)


@app.route('/img/<path:filename>')
def serve_img(filename):
    return send_from_directory(os.path.join(HTML_DIR, 'img'), filename)


# ---------------------------------------------------------------------------
# JSON API  (replaces api.php?q=…)
# ---------------------------------------------------------------------------
@app.route('/api')
def api():
    q = request.args.get('q', 'status')

    # --- status ---
    if q == 'status':
        conn = get_db()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, mode, callsign, dgid, slot, source, active, ber, duration, "
                    "DATE_FORMAT(updated_at, '%%Y-%%m-%%d %%H:%%i:%%s') AS updated_at "
                    "FROM status WHERE id = 1"
                )
                row = cur.fetchone()
        finally:
            conn.close()
        if row:
            row['country_code'] = prefix_to_country(row.get('callsign'))
        return jsonify(row or {})

    # --- lastheard ---
    if q == 'lastheard':
        conn = get_db()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT callsign, mode, dgid, slot, source, duration, ber, "
                    "DATE_FORMAT(ts, '%%Y-%%m-%%d %%H:%%i:%%s') AS ts "
                    "FROM lastheard ORDER BY ts DESC LIMIT 10"
                )
                rows = cur.fetchall()
        finally:
            conn.close()
        for r in rows:
            r['country_code'] = prefix_to_country(r.get('callsign'))
        return jsonify(rows)

    # --- activity48h ---
    if q == 'activity48h':
        conn = get_db()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT DATE_FORMAT(ts, '%%Y-%%m-%%d %%H:00:00') AS hour, "
                    "SUM(source = 'RF') AS rf, SUM(source = 'NET') AS net "
                    "FROM lastheard WHERE ts >= NOW() - INTERVAL 48 HOUR "
                    "GROUP BY hour ORDER BY hour ASC"
                )
                rows = cur.fetchall()
        finally:
            conn.close()
        # ensure int
        for r in rows:
            r['rf'] = int(r['rf'] or 0)
            r['net'] = int(r['net'] or 0)
        return jsonify(rows)

    # --- activityByMode48h ---
    if q == 'activityByMode48h':
        conn = get_db()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT mode_norm, COUNT(*) AS cnt FROM (
                      SELECT CASE
                        WHEN mode LIKE 'D-Star%%' THEN 'dstar'
                        WHEN mode LIKE 'System Fusion%%' OR mode LIKE 'YSF%%' THEN 'ysf'
                        WHEN mode LIKE 'DMR%%' THEN 'dmr'
                        WHEN mode LIKE 'NXDN%%' THEN 'nxdn'
                        WHEN mode LIKE 'P25%%' THEN 'p25'
                        ELSE NULL END AS mode_norm
                      FROM lastheard WHERE ts >= NOW() - INTERVAL 48 HOUR
                    ) t WHERE mode_norm IS NOT NULL GROUP BY mode_norm
                """)
                rows = cur.fetchall()
        finally:
            conn.close()
        out = {'dstar': 0, 'ysf': 0, 'dmr': 0, 'nxdn': 0, 'p25': 0}
        for r in rows:
            out[r['mode_norm'].lower()] = int(r['cnt'])
        return jsonify(out)

    # --- activityByMode48hSplit ---
    if q == 'activityByMode48hSplit':
        conn = get_db()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT mode_norm, UPPER(source) AS src, COUNT(*) AS cnt FROM (
                      SELECT CASE
                        WHEN mode LIKE 'D-Star%%' THEN 'dstar'
                        WHEN mode LIKE 'System Fusion%%' OR mode LIKE 'YSF%%' THEN 'ysf'
                        WHEN mode LIKE 'DMR%%' THEN 'dmr'
                        WHEN mode LIKE 'NXDN%%' THEN 'nxdn'
                        WHEN mode LIKE 'P25%%' THEN 'p25'
                        ELSE NULL END AS mode_norm,
                        source, ts
                      FROM lastheard WHERE ts >= NOW() - INTERVAL 48 HOUR
                    ) t WHERE mode_norm IS NOT NULL
                      AND (source = 'RF' OR source = 'NET')
                    GROUP BY mode_norm, src
                """)
                rows = cur.fetchall()
        finally:
            conn.close()
        out = {m: {'RF': 0, 'NET': 0} for m in ('dstar', 'ysf', 'dmr', 'nxdn', 'p25')}
        for r in rows:
            m = r['mode_norm'].lower()
            s = 'RF' if r['src'] == 'RF' else 'NET'
            out[m][s] = int(r['cnt'])
        return jsonify(out)

    # --- heatmap30d ---
    if q == 'heatmap30d':
        conn = get_db()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT DAYOFWEEK(ts) AS dow, HOUR(ts) AS hh, COUNT(*) AS cnt "
                    "FROM lastheard WHERE ts >= NOW() - INTERVAL 30 DAY "
                    "GROUP BY dow, hh ORDER BY dow, hh"
                )
                rows = cur.fetchall()
        finally:
            conn.close()
        for r in rows:
            r['dow'] = int(r['dow'])
            r['hh'] = int(r['hh'])
            r['cnt'] = int(r['cnt'])
        return jsonify(rows)

    # --- avgDurationByMode ---
    if q == 'avgDurationByMode':
        conn = get_db()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT mode, ROUND(AVG(duration), 3) AS avg "
                    "FROM lastheard WHERE mode IS NOT NULL AND duration IS NOT NULL "
                    "GROUP BY mode ORDER BY mode"
                )
                rows = cur.fetchall()
        finally:
            conn.close()
        for r in rows:
            r['avg'] = float(r['avg']) if r['avg'] is not None else 0
        return jsonify(rows)

    # --- callsignTop10Count ---
    if q == 'callsignTop10Count':
        conn = get_db()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT UPPER(callsign) AS callsign, COUNT(*) AS cnt "
                    "FROM lastheard WHERE callsign IS NOT NULL AND callsign <> '' "
                    "GROUP BY UPPER(callsign) ORDER BY cnt DESC LIMIT 10"
                )
                rows = cur.fetchall()
        finally:
            conn.close()
        for r in rows:
            r['cnt'] = int(r['cnt'])
            r['country_code'] = prefix_to_country(r.get('callsign'))
        return jsonify(rows)

    # --- callsignTop10Duration ---
    if q == 'callsignTop10Duration':
        conn = get_db()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT UPPER(callsign) AS callsign, ROUND(SUM(duration), 3) AS sec "
                    "FROM lastheard WHERE callsign IS NOT NULL AND callsign <> '' "
                    "AND duration IS NOT NULL "
                    "GROUP BY UPPER(callsign) ORDER BY sec DESC LIMIT 10"
                )
                rows = cur.fetchall()
        finally:
            conn.close()
        for r in rows:
            r['sec'] = float(r['sec']) if r['sec'] is not None else 0
            r['country_code'] = prefix_to_country(r.get('callsign'))
        return jsonify(rows)

    # --- hallOfFame ---
    if q == 'hallOfFame':
        hrs = max(1, int(request.args.get('since_h', 720)))
        limit = max(1, min(50, int(request.args.get('limit', 10))))
        conn = get_db()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    WITH base AS (
                      SELECT UPPER(callsign) AS callsign,
                             COUNT(*) AS qso_count,
                             SUM(duration) AS total_sec,
                             AVG(duration) AS avg_sec
                      FROM lastheard
                      WHERE callsign IS NOT NULL AND callsign <> ''
                        AND duration IS NOT NULL AND duration >= 15
                        AND ts >= NOW() - INTERVAL %s HOUR
                      GROUP BY UPPER(callsign)
                    ),
                    mx AS (
                      SELECT MAX(qso_count) AS max_qso, MAX(total_sec) AS max_sec FROM base
                    )
                    SELECT
                      b.callsign,
                      b.qso_count,
                      ROUND(b.total_sec, 3) AS total_sec,
                      ROUND(b.avg_sec, 3) AS avg_sec,
                      ROUND(
                        (CASE WHEN mx.max_qso > 0 THEN b.qso_count / mx.max_qso ELSE 0 END) * 60
                        + (CASE WHEN mx.max_sec > 0 THEN b.total_sec / mx.max_sec ELSE 0 END) * 40
                      , 3) AS score
                    FROM base b CROSS JOIN mx
                    ORDER BY score DESC, b.qso_count DESC, b.total_sec DESC
                    LIMIT %s
                """, (hrs, limit))
                rows = cur.fetchall()
        finally:
            conn.close()
        for r in rows:
            r['qso_count'] = int(r['qso_count'])
            r['total_sec'] = float(r['total_sec']) if r['total_sec'] is not None else 0
            r['avg_sec'] = float(r['avg_sec']) if r['avg_sec'] is not None else 0
            r['score'] = float(r['score']) if r['score'] is not None else 0
            r['country_code'] = prefix_to_country(r.get('callsign'))
        return jsonify(rows)

    # --- reflector ---
    if q == 'reflector':
        conn = get_db()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT dstar, dmr, fusion, nxdn, p25, "
                    "DATE_FORMAT(updated_at, '%%Y-%%m-%%d %%H:%%i:%%s') AS updated_at "
                    "FROM reflector WHERE id = 1 LIMIT 1"
                )
                row = cur.fetchone()
        finally:
            conn.close()
        if row:
            for k in ('dstar', 'dmr', 'fusion', 'nxdn', 'p25'):
                if row[k] is None:
                    row[k] = '-----'
        return jsonify(row or {})

    # --- reflector_lists ---
    if q == 'reflector_lists':
        return jsonify(parse_host_files())

    # --- localconfig ---
    if q == 'localconfig':
        conn = get_db()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT callsign, duplex, rxfreq, txfreq, latitude, longitude, "
                    "location, description, "
                    "DATE_FORMAT(updated_at, '%%Y-%%m-%%d %%H:%%i:%%s') AS updated_at "
                    "FROM config_inbox LIMIT 1"
                )
                row = cur.fetchone()
        finally:
            conn.close()
        return jsonify(row or {})

    # --- config_inbox ---
    if q == 'config_inbox':
        conn = get_db()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT
                      callsign       AS Callsign,
                      module         AS Module,
                      dmr_id         AS Id,
                      duplex         AS Duplex,
                      rxfreq         AS RXFrequency,
                      txfreq         AS TXFrequency,
                      latitude       AS Latitude,
                      longitude      AS Longitude,
                      height         AS Height,
                      location       AS Location,
                      description    AS Description,
                      url            AS URL,
                      reflector1     AS _reflector_raw,
                      ysf_suffix     AS Suffix,
                      ysf_startup    AS Startup,
                      ysf_options    AS Options,
                      dmr_address    AS Address,
                      dmr_password   AS Password,
                      dmr_name       AS Name,
                      nxdn_startup   AS NxdnStartup,
                      nxdn_ran       AS NxdnRAN,
                      p25_startup    AS P25Startup,
                      p25_nac        AS P25NAC,
                      dcs_enabled    AS dcsEnabled,
                      dextra_enabled AS dextraEnabled,
                      dplus_enabled  AS dplusEnabled,
                      xlx_enabled    AS xlxEnabled,
                      bm_api_key     AS BmApiKey,
                      is_new         AS is_new,
                      DATE_FORMAT(updated_at, '%%Y-%%m-%%d %%H:%%i:%%s') AS updated_at
                    FROM config_inbox WHERE id=1 LIMIT 1
                """)
                row = cur.fetchone()
        finally:
            conn.close()
        if row:
            raw = (row.get('_reflector_raw') or '').upper().strip()
            raw = re.sub(r'\s+', ' ', raw)
            base = raw
            mod = None
            m = re.match(r'^([A-Z]+[0-9]+)\s*([A-Z])?$', raw)
            if m:
                base = m.group(1)
                mod = m.group(2)
            fallback_mod = (row.get('Module') or 'B')[0].upper()
            row['reflector1'] = base
            row['reflector_module'] = mod or fallback_mod
            del row['_reflector_raw']
        return jsonify(row or {})

    # --- bm_tgs ---
    if q == 'bm_tgs':
        device_id = request.args.get('id')
        conn = get_db()
        try:
            with conn.cursor() as cur:
                if device_id is None:
                    cur.execute(
                        "SELECT dmr_id, bm_api_key FROM config_inbox WHERE id=1 LIMIT 1"
                    )
                    row = cur.fetchone()
                    device_id = row.get('dmr_id') if row else None
                    api_key = row.get('bm_api_key') if row else None
                else:
                    cur.execute(
                        "SELECT bm_api_key FROM config_inbox WHERE id=1 LIMIT 1"
                    )
                    row = cur.fetchone()
                    api_key = row.get('bm_api_key') if row else None
        finally:
            conn.close()

        # Simulated API key (same as PHP original)
        api_key = '12345'

        if not device_id or not api_key:
            return jsonify({
                'error': 'missing device id or api key',
                'error_code': 'NO_API_KEY',
            }), 400

        # 1) Static TGs
        stat = bm_api_get_raw(
            f'/v2/device/{device_id}/talkgroup', api_key, 8, True
        )
        if stat['code'] in (401, 403):
            return jsonify({
                'error': 'invalid or missing BrandMeister API key',
                'error_code': 'BAD_API_KEY',
            }), 401
        static_arr = stat['json'] if isinstance(stat['json'], list) else []

        # 2) Dynamic TGs
        dyn = bm_api_get_raw(
            f'/v2/device/{device_id}/talkgroup/dynamic', api_key, 6, True
        )
        dynamic_arr = (
            dyn['json']
            if 200 <= dyn['code'] < 300 and isinstance(dyn['json'], list)
            else []
        )

        # 3) Device meta
        meta = bm_api_get_raw(f'/v2/device/{device_id}', api_key, 4, True)
        dev = meta['json'] if isinstance(meta['json'], dict) else {}

        def normalize(arr):
            out = []
            for x in arr:
                slot = int(x.get('slot') or x.get('timeslot') or 0)
                tg = int(
                    x.get('talkgroup') or x.get('tg') or x.get('id') or 0
                )
                if tg > 0:
                    out.append({'slot': 1 if slot == 1 else 2, 'tg': tg})
            return out

        result = {
            'device': {
                'id': device_id,
                'name': dev.get('name'),
                'type': dev.get('type'),
            },
            'static': {'TS1': [], 'TS2': []},
            'dynamic': {'TS1': [], 'TS2': []},
            'updated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        }

        for x in normalize(static_arr):
            ts_key = 'TS1' if x['slot'] == 1 else 'TS2'
            result['static'][ts_key].append(x['tg'])
        for x in normalize(dynamic_arr):
            ts_key = 'TS1' if x['slot'] == 1 else 'TS2'
            result['dynamic'][ts_key].append(x['tg'])

        for kind in ('static', 'dynamic'):
            for ts in ('TS1', 'TS2'):
                result[kind][ts] = sorted(set(result[kind][ts]))

        return jsonify(result)

    # --- unknown q ---
    return jsonify({'error': 'bad query'}), 400


# ---------------------------------------------------------------------------
# Save config  (replaces save_config.php)
# ---------------------------------------------------------------------------
@app.route('/save_config', methods=['POST'])
def save_config():
    given_pw = request.form.get('ConfigPassword', '')
    if not CONFIG_PASSWORD or not hmac.compare_digest(CONFIG_PASSWORD, given_pw):
        return jsonify({'ok': False, 'error': 'auth required'}), 401

    expected = [
        'Callsign', 'Module', 'Id', 'Duplex', 'RXFrequency', 'TXFrequency',
        'Latitude', 'Longitude', 'Height', 'Location', 'Description', 'URL',
        'reflector1', 'reflector_module', 'Suffix', 'Startup', 'Options',
        'Address', 'Password', 'Name', 'BmApiKey',
        'NxdnStartup', 'NxdnRAN', 'P25Startup', 'P25NAC',
        'dcsEnabled', 'dextraEnabled', 'dplusEnabled', 'xlxEnabled',
    ]

    data = {}
    for k in expected:
        v = request.form.get(k)
        data[k] = v.strip() if v is not None else None

    # normalize lat/lon comma → dot
    for k in ('Latitude', 'Longitude'):
        if data[k] is not None:
            data[k] = data[k].replace(',', '.')

    # validate
    errors = []
    if not data['Callsign'] or not re.match(r'^[A-Za-z0-9/]{3,}$', data['Callsign']):
        errors.append('Invalid callsign')
    for hz in ('RXFrequency', 'TXFrequency'):
        if not data[hz] or not re.match(r'^\d+$', data[hz]):
            errors.append(f'{hz} must be an integer number (Hz)')
    if not data['Id'] or not re.match(r'^\d+$', data['Id']):
        errors.append('Id (DMR) missing/invalid')
    try:
        float(data['Latitude'])
        float(data['Longitude'])
    except (TypeError, ValueError):
        errors.append('Latitude/Longitude invalid')

    if errors:
        return jsonify({'ok': False, 'error': '; '.join(errors)})

    # cast types
    duplex = int(data.get('Duplex') or 0)
    rxfreq = int(data['RXFrequency'])
    txfreq = int(data['TXFrequency'])
    lat = float(data['Latitude'])
    lon = float(data['Longitude'])
    height = int(data['Height']) if data.get('Height') else None
    dmr_id = int(data['Id'])
    refl_base = (data.get('reflector1') or '').upper().strip()
    refl_module = (data.get('reflector_module') or '')[0:1].upper()
    reflector1_combined = f'{refl_base} {refl_module}'.strip()

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO config_inbox (
                  id, callsign, module, dmr_id, duplex, rxfreq, txfreq,
                  latitude, longitude, height,
                  location, description, url, reflector1,
                  ysf_suffix, ysf_startup, ysf_options,
                  dmr_address, dmr_password, dmr_name, bm_api_key,
                  nxdn_startup, nxdn_ran, p25_startup, p25_nac,
                  dcs_enabled, dextra_enabled, dplus_enabled, xlx_enabled,
                  is_new
                ) VALUES (
                  1, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                  %s, %s, %s, %s,
                  %s, %s, %s,
                  %s, %s, %s, %s,
                  %s, %s, %s, %s,
                  %s, %s, %s, %s,
                  'GUI'
                )
                ON DUPLICATE KEY UPDATE
                  callsign=VALUES(callsign), module=VALUES(module),
                  dmr_id=VALUES(dmr_id), duplex=VALUES(duplex),
                  rxfreq=VALUES(rxfreq), txfreq=VALUES(txfreq),
                  latitude=VALUES(latitude), longitude=VALUES(longitude),
                  height=VALUES(height), location=VALUES(location),
                  description=VALUES(description), url=VALUES(url),
                  reflector1=VALUES(reflector1),
                  ysf_suffix=VALUES(ysf_suffix), ysf_startup=VALUES(ysf_startup),
                  ysf_options=VALUES(ysf_options),
                  dmr_address=VALUES(dmr_address), dmr_password=VALUES(dmr_password),
                  dmr_name=VALUES(dmr_name), bm_api_key=VALUES(bm_api_key),
                  nxdn_startup=VALUES(nxdn_startup), nxdn_ran=VALUES(nxdn_ran),
                  p25_startup=VALUES(p25_startup), p25_nac=VALUES(p25_nac),
                  dcs_enabled=VALUES(dcs_enabled), dextra_enabled=VALUES(dextra_enabled),
                  dplus_enabled=VALUES(dplus_enabled), xlx_enabled=VALUES(xlx_enabled),
                  is_new='GUI', updated_at=CURRENT_TIMESTAMP
            """, (
                data['Callsign'].upper(),
                (data.get('Module') or 'B')[0:1].upper(),
                dmr_id, duplex, rxfreq, txfreq, lat, lon, height,
                data.get('Location') or None,
                data.get('Description') or None,
                data.get('URL') or None,
                reflector1_combined,
                data.get('Suffix') or None,
                data.get('Startup') or None,
                data.get('Options') or None,
                data.get('Address') or None,
                data.get('Password') or None,
                data.get('Name') or None,
                data.get('BmApiKey') or None,
                data.get('NxdnStartup') or None,
                data.get('NxdnRAN') or None,
                data.get('P25Startup') or None,
                data.get('P25NAC') or None,
                '1' if data.get('dcsEnabled') and data['dcsEnabled'] != '0' else '0',
                '1' if data.get('dextraEnabled') and data['dextraEnabled'] != '0' else '0',
                '1' if data.get('dplusEnabled') and data['dplusEnabled'] != '0' else '0',
                '1' if data.get('xlxEnabled') and data['xlxEnabled'] != '0' else '0',
            ))
        conn.commit()
    except Exception as e:
        conn.rollback()
        return jsonify({'ok': False, 'error': str(e)}), 500
    finally:
        conn.close()

    count = sum(1 for k in expected if data.get(k))
    return jsonify({
        'ok': True,
        'stored_table': 'config_inbox',
        'is_new': 'GUI',
        'count': count,
    })


# ---------------------------------------------------------------------------
# YSF command  (replaces ysf_command.php)
# ---------------------------------------------------------------------------
@app.route('/ysf_command', methods=['POST'])
def ysf_command():
    given_pw = request.form.get('ConfigPassword', '')
    if not CONFIG_PASSWORD or not hmac.compare_digest(CONFIG_PASSWORD, given_pw):
        return jsonify({'ok': False, 'error': 'auth required'}), 401

    cmd = (request.form.get('cmd') or '').strip()
    if cmd not in ('disconnect', 'connect'):
        return jsonify({'ok': False, 'error': 'Invalid command'}), 400

    if cmd == 'disconnect':
        payload = 'UnLink'
    else:
        reflector = (request.form.get('reflector') or '').strip()
        if not reflector:
            return jsonify({'ok': False, 'error': 'Missing reflector'}), 400
        payload = f'LinkYSF {reflector}'

    host = '127.0.0.1'
    port = 6073
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(1.0)
        sock.sendto(payload.encode('utf-8'), (host, port))
        sock.close()
    except OSError as e:
        return jsonify({'ok': False, 'error': f'Socket error: {e}'}), 500

    return jsonify({'ok': True, 'sent': payload})


# ---------------------------------------------------------------------------
# Error handlers
# ---------------------------------------------------------------------------
@app.errorhandler(404)
def not_found(e):
    return jsonify({'error': 'not found'}), 404


@app.errorhandler(500)
def server_error(e):
    return jsonify({'error': 'internal server error'}), 500


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8080, debug=False)
