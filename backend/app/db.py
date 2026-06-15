"""Persistence layer — Cloud SQL PostgreSQL (relational schema).

Tables are properly normalized with predefined columns for all indexed/queryable fields.
JSONB is used only for complex nested structures (locations, eeo, config, raw, suggestions, history).

Connection strategy
-------------------
* Cloud Run  (K_SERVICE env var is set):
    Unix socket  /cloudsql/<DB_INSTANCE_CONNECTION_NAME>
* Local dev (Cloud SQL Auth Proxy running in TCP mode):
    TCP  DB_HOST:DB_PORT  (proxy forwards to Cloud SQL)

Run the proxy locally:
  cloud-sql-proxy neon-glyph-444412-d5:us-central1:agentme-sql --port 5432
"""
import json, os, threading
from datetime import datetime
from .config import settings

_pg_pool = None
_pg_lock = threading.Lock()


def _build_dsn() -> str:
    base = f"dbname={settings.DB_NAME} user={settings.DB_USER} password={settings.DB_PASSWORD}"
    # Cloud Run sets K_SERVICE for services and CLOUD_RUN_JOB for jobs — either
    # means we should use the Cloud SQL Unix socket instead of TCP.
    on_cloud_run = os.getenv("K_SERVICE") or os.getenv("CLOUD_RUN_JOB")
    if on_cloud_run and settings.DB_INSTANCE_CONNECTION_NAME:
        socket_path = f"/cloudsql/{settings.DB_INSTANCE_CONNECTION_NAME}"
        return f"host={socket_path} {base}"
    # Local or any TCP connection (Cloud SQL Auth Proxy in TCP mode)
    return f"host={settings.DB_HOST} port={settings.DB_PORT} {base}"


def _close_pool():
    """Close and reset the connection pool (used for reconnection after failures)."""
    global _pg_pool
    if _pg_pool is not None:
        try:
            _pg_pool.closeall()
        except Exception:
            pass
    _pg_pool = None

def _test_conn(conn):
    """Test if a connection is still valid to the server."""
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
        return True
    except Exception:
        return False

def _get_pool():
    global _pg_pool
    if _pg_pool is not None:
        return _pg_pool
    with _pg_lock:
        if _pg_pool is not None:
            return _pg_pool
        import psycopg2
        from psycopg2 import pool as pg_pool
        _pg_pool = pg_pool.ThreadedConnectionPool(minconn=1, maxconn=10, dsn=_build_dsn())
        return _pg_pool


def _row_to_dict(row, columns):
    """Convert a psycopg2 row to a dict based on column names."""
    if row is None:
        return None
    d = {}
    for i, col in enumerate(columns):
        val = row[i]
        # Handle arrays
        if isinstance(val, (list, tuple)) and col not in ('locations', 'eeo', 'config', 'raw', 'suggestions', 'history'):
            d[col] = list(val) if val else []
        # Handle JSONB
        elif isinstance(val, dict):
            d[col] = val
        else:
            d[col] = val
    return d


class PostgresCollection:
    """Base collection class for relational tables."""
    def __init__(self, table: str):
        self.table = table

    def _conn(self):
        """Get a validated connection from the pool, with reconnection on failure."""
        pool = _get_pool()
        conn = pool.getconn()
        
        # Test if connection is valid; if not, close it and retry once
        if not _test_conn(conn):
            pool.putconn(conn, close=True)
            # Recreate pool and get a fresh connection
            _close_pool()
            pool = _get_pool()
            conn = pool.getconn()
        
        return conn

    def _put_conn(self, conn):
        _get_pool().putconn(conn)

    def get(self, key: str):
        raise NotImplementedError

    def put(self, key: str, value: dict):
        raise NotImplementedError

    def delete(self, key: str):
        raise NotImplementedError

    def all(self) -> list[dict]:
        raise NotImplementedError

    def query(self, **eq) -> list[dict]:
        raise NotImplementedError


class UsersCollection(PostgresCollection):
    """Users table: keyed by email (no separate key column)."""
    
    def get(self, email: str):
        conn = self._conn()
        try:
            with conn.cursor() as cur:
                cur.execute(f"""
                    SELECT email, name, picture, password_hash, created_at, 
                           job_titles, core_skills, resume_location, work_types,
                           locations, eeo, min_match_pct, bypass_resume_approval,
                           auto_apply, generic_resume_path, generic_resume_text
                    FROM {self.table} WHERE email = %s
                """, (email,))
                row = cur.fetchone()
                if not row:
                    return None
                columns = ['email', 'name', 'picture', 'password_hash', 'created_at',
                          'job_titles', 'core_skills', 'resume_location', 'work_types',
                          'locations', 'eeo', 'min_match_pct', 'bypass_resume_approval',
                          'auto_apply', 'generic_resume_path', 'generic_resume_text']
                return _row_to_dict(row, columns)
        finally:
            self._put_conn(conn)

    def put(self, email: str, value: dict):
        conn = self._conn()
        try:
            with conn.cursor() as cur:
                cur.execute(f"""
                    INSERT INTO {self.table} (
                        email, name, picture, password_hash, job_titles, core_skills,
                        resume_location, work_types, locations, eeo, min_match_pct,
                        bypass_resume_approval, auto_apply, generic_resume_path,
                        generic_resume_text
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (email) DO UPDATE SET
                        name = EXCLUDED.name,
                        picture = EXCLUDED.picture,
                        password_hash = EXCLUDED.password_hash,
                        job_titles = EXCLUDED.job_titles,
                        core_skills = EXCLUDED.core_skills,
                        resume_location = EXCLUDED.resume_location,
                        work_types = EXCLUDED.work_types,
                        locations = EXCLUDED.locations,
                        eeo = EXCLUDED.eeo,
                        min_match_pct = EXCLUDED.min_match_pct,
                        bypass_resume_approval = EXCLUDED.bypass_resume_approval,
                        auto_apply = EXCLUDED.auto_apply,
                        generic_resume_path = EXCLUDED.generic_resume_path,
                        generic_resume_text = EXCLUDED.generic_resume_text
                """, (
                    email,
                    value.get('name', ''),
                    value.get('picture', ''),
                    value.get('password_hash', ''),
                    value.get('job_titles', []),
                    value.get('core_skills', []),
                    value.get('resume_location', ''),
                    value.get('work_types', ['onsite', 'hybrid', 'remote']),
                    json.dumps(value.get('locations', {}), default=str),
                    json.dumps(value.get('eeo', {}), default=str),
                    value.get('min_match_pct', 80),
                    value.get('bypass_resume_approval', False),
                    value.get('auto_apply', False),
                    value.get('generic_resume_path', ''),
                    value.get('generic_resume_text', '')
                ))
            conn.commit()
        finally:
            self._put_conn(conn)

    def delete(self, email: str):
        conn = self._conn()
        try:
            with conn.cursor() as cur:
                cur.execute(f"DELETE FROM {self.table} WHERE email = %s", (email,))
            conn.commit()
        finally:
            self._put_conn(conn)

    def all(self) -> list[dict]:
        conn = self._conn()
        try:
            with conn.cursor() as cur:
                cur.execute(f"""
                    SELECT email, name, picture, password_hash, created_at,
                           job_titles, core_skills, resume_location, work_types,
                           locations, eeo, min_match_pct, bypass_resume_approval,
                           auto_apply, generic_resume_path, generic_resume_text
                    FROM {self.table}
                """)
                columns = ['email', 'name', 'picture', 'password_hash', 'created_at',
                          'job_titles', 'core_skills', 'resume_location', 'work_types',
                          'locations', 'eeo', 'min_match_pct', 'bypass_resume_approval',
                          'auto_apply', 'generic_resume_path', 'generic_resume_text']
                return [_row_to_dict(row, columns) for row in cur.fetchall()]
        finally:
            self._put_conn(conn)

    def query(self, **eq) -> list[dict]:
        # Users table doesn't support complex queries
        return self.all()


class GenericCollection(PostgresCollection):
    """Generic collection for watchlist, user_company, jobs, applications.
    Handles id-keyed tables with optional query support."""
    
    def __init__(self, table: str, columns: list):
        super().__init__(table)
        self.columns = columns

    def get(self, key: str):
        conn = self._conn()
        try:
            with conn.cursor() as cur:
                cols_str = ', '.join(self.columns)
                cur.execute(f"SELECT {cols_str} FROM {self.table} WHERE id = %s", (key,))
                row = cur.fetchone()
                return _row_to_dict(row, self.columns) if row else None
        finally:
            self._put_conn(conn)

    def put(self, key: str, value: dict):
        """Insert or update a record. Raises exception on unique constraint violations
        (e.g., duplicate jobs on (employer,url) or duplicate applications on (user_email,employer,job_id))."""
        conn = self._conn()
        try:
            with conn.cursor() as cur:
                # Build INSERT/UPDATE statement dynamically
                placeholders = ', '.join(['%s'] * len(self.columns))
                col_names = ', '.join(self.columns)
                update_set = ', '.join([f"{c} = EXCLUDED.{c}" for c in self.columns if c != 'id'])
                
                # Convert JSONB columns to JSON strings and handle empty datetime fields
                jsonb_cols = {'locations', 'eeo', 'config', 'raw', 'suggestions', 'history', 'parked_context'}
                datetime_cols = {'created_at', 'added_at', 'last_verified', 'last_polled', 'updated_at', 'posted_at'}
                values = []
                for c in self.columns:
                    val = value.get(c)
                    # Convert JSONB dict or list to JSON string
                    if c in jsonb_cols and isinstance(val, (dict, list)):
                        val = json.dumps(val)
                    # Convert empty strings to None for datetime fields
                    elif c in datetime_cols and val == '':
                        val = None
                    values.append(val)
                
                cur.execute(f"""
                    INSERT INTO {self.table} ({col_names}) VALUES ({placeholders})
                    ON CONFLICT (id) DO UPDATE SET {update_set}
                """, tuple(values))
            conn.commit()
        except Exception as e:
            # Re-raise to allow caller to handle duplicates
            conn.rollback()
            raise
        finally:
            self._put_conn(conn)

    def delete(self, key: str):
        conn = self._conn()
        try:
            with conn.cursor() as cur:
                cur.execute(f"DELETE FROM {self.table} WHERE id = %s", (key,))
            conn.commit()
        finally:
            self._put_conn(conn)

    def all(self) -> list[dict]:
        conn = self._conn()
        try:
            with conn.cursor() as cur:
                cols_str = ', '.join(self.columns)
                cur.execute(f"SELECT {cols_str} FROM {self.table}")
                return [_row_to_dict(row, self.columns) for row in cur.fetchall()]
        finally:
            self._put_conn(conn)

    def query(self, **eq) -> list[dict]:
        if not eq:
            return self.all()
        
        conn = self._conn()
        try:
            with conn.cursor() as cur:
                where_clauses = []
                values = []
                for col, val in eq.items():
                    if col in self.columns:
                        where_clauses.append(f"{col} = %s")
                        values.append(val)
                
                if not where_clauses:
                    return self.all()
                
                cols_str = ', '.join(self.columns)
                where_str = ' AND '.join(where_clauses)
                cur.execute(f"SELECT {cols_str} FROM {self.table} WHERE {where_str}", values)
                return [_row_to_dict(row, self.columns) for row in cur.fetchall()]
        finally:
            self._put_conn(conn)


def collection(name: str) -> PostgresCollection:
    """Factory function to create appropriate collection type."""
    if name == settings.DB_TABLE_USERS:
        return UsersCollection(name)
    elif name == settings.DB_TABLE_WATCHLIST:
        return GenericCollection(name, [
            'id', 'employer', 'ats', 'api_base_url', 'careers_url', 'config',
            'status', 'added_at', 'last_verified', 'last_polled'
        ])
    elif name == settings.DB_TABLE_USER_COMPANY:
        return GenericCollection(name, [
            'id', 'user_email', 'employer', 'credentials_ref', 'auth_verified',
            'employer_resume_path', 'resume_version'
        ])
    elif name == settings.DB_TABLE_JOBS:
        return GenericCollection(name, [
            'id', 'employer', 'title', 'location', 'url', 'posted_at', 'description', 'raw'
        ])
    elif name == settings.DB_TABLE_APPLICATIONS:
        return GenericCollection(name, [
            'id', 'user_email', 'employer', 'job_id', 'job_title', 'job_url',
            'match_score', 'missing_skills', 'suggestions', 'user_notes',
            'resume_used_path', 'custom_resume_path', 'status', 'parked_context', 'created_at',
            'updated_at', 'history'
        ])
    else:
        return GenericCollection(name, [])


# Canonical collections — table names come from env.yaml via settings
users        = collection(settings.DB_TABLE_USERS)
watchlist    = collection(settings.DB_TABLE_WATCHLIST)       # application-level employers + ATS urls
user_company = collection(settings.DB_TABLE_USER_COMPANY)    # per-user subscriptions to companies
jobs         = collection(settings.DB_TABLE_JOBS)            # pulled postings cache
applications = collection(settings.DB_TABLE_APPLICATIONS)

