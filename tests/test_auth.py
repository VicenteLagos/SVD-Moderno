import unittest
import os
import sqlite3
from app import app
import db


class SVDAuthTestCase(unittest.TestCase):
    """Pruebas del sistema de autenticación y auditoría de SVD.

    Usa una base de datos SQLite de prueba aislada (.data/test_svd_auth.db),
    distinta de la base de datos real, para no contaminar datos locales.
    """

    def setUp(self):
        app.config['TESTING'] = True
        app.config['WTF_CSRF_ENABLED'] = False
        app.config['SECRET_KEY'] = 'test-secret'

        # Redirigir todas las operaciones de BD a una base de datos de prueba.
        # El módulo `db` lee la variable global DB_PATH en tiempo de llamada,
        # así que basta con reemplazarla para que app y tests usen la misma
        # base de datos aislada.
        self.test_db = '.data/test_svd_auth.db'
        self._original_db_path = db.DB_PATH
        db.DB_PATH = self.test_db

        os.makedirs('.data', exist_ok=True)
        if os.path.exists(self.test_db):
            os.remove(self.test_db)

        # Crear las tablas en la base de datos de prueba.
        conn = db._get_conn()
        conn.close()

        self.client = app.test_client()

    def tearDown(self):
        db.DB_PATH = self._original_db_path
        if os.path.exists(self.test_db):
            try:
                os.remove(self.test_db)
            except OSError:
                pass

    # ------------------------------------------------------------------
    # Helper: crea un usuario aprobado directamente en la base de datos
    # (simula el bootstrap del administrador, sin depender de sesiones HTTP).
    # ------------------------------------------------------------------
    def _create_approved_user(self, email, password):
        pw_hash = db.hash_password(password)
        uid = db.create_user(email, pw_hash, status='approved')
        db.log_action(uid, 'register', f'Usuario {email} creado (approved, prueba)')
        return uid

    def _set_user_status(self, email, status):
        conn = db._get_conn()
        conn.execute(
            "UPDATE users SET status = ? WHERE email = ?",
            (status, email),
        )
        conn.commit()
        conn.close()

    # ------------------------------------------------------------------
    # Pruebas
    # ------------------------------------------------------------------
    def test_unauthorized_redirect(self):
        """El acceso a una ruta protegida sin sesión redirige a /login."""
        response = self.client.get('/')
        self.assertEqual(response.status_code, 302)
        self.assertIn('/login', response.location)

    def test_registration_valid_domain(self):
        """Registro con @sag.gob.cl crea un usuario en estado 'pending'."""
        response = self.client.post(
            '/register',
            data={'email': 'test@sag.gob.cl', 'password': 'password123'},
            follow_redirects=True,
        )
        # La página de login muestra el aviso de registro exitoso/pending.
        self.assertIn(b'pending', response.data)

        conn = db._get_conn()
        user = conn.execute(
            "SELECT status FROM users WHERE email = 'test@sag.gob.cl'"
        ).fetchone()
        conn.close()
        self.assertIsNotNone(user)
        self.assertEqual(user[0], 'pending')

    def test_registration_invalid_domain(self):
        """Registro con un dominio no permitido es rechazado."""
        response = self.client.post(
            '/register',
            data={'email': 'hacker@gmail.com', 'password': 'password123'},
            follow_redirects=True,
        )
        self.assertIn(b'Solo se aceptan emails institucionales', response.data)

        # No debe existir ningún usuario con ese email.
        conn = db._get_conn()
        row = conn.execute(
            "SELECT 1 FROM users WHERE email = 'hacker@gmail.com'"
        ).fetchone()
        conn.close()
        self.assertIsNone(row)

    def test_login_unapproved_user(self):
        """Un usuario pendiente no puede iniciar sesión."""
        self.client.post(
            '/register',
            data={'email': 'pending@sag.gob.cl', 'password': 'password123'},
        )

        response = self.client.post(
            '/login',
            data={'email': 'pending@sag.gob.cl', 'password': 'password123'},
            follow_redirects=True,
        )
        # El mensaje de flash indica que la cuenta sigue pendiente.
        self.assertIn(b'pending', response.data)

    def test_admin_approve_route_is_protected(self):
        """/admin/approve exige sesión (redirige a login si no hay)."""
        uid = self._create_approved_user('user@sag.gob.cl', 'password123')
        # Como no hay sesión, la ruta protegida debe redirigir.
        response = self.client.get(f'/admin/approve/{uid}')
        self.assertEqual(response.status_code, 302)
        self.assertIn('/login', response.location)

    def test_login_approved_user(self):
        """Un usuario aprobado puede iniciar sesión y llega al index."""
        self._create_approved_user('approved@sag.gob.cl', 'password123')

        response = self.client.post(
            '/login',
            data={'email': 'approved@sag.gob.cl', 'password': 'password123'},
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        # El navbar autenticado muestra el botón de cierre de sesión.
        self.assertIn(b'Cerrar sesi', response.data)

    def test_audit_log_entries(self):
        """Cada acción de registro escribe una entrada en audit_logs."""
        self.client.post(
            '/register',
            data={'email': 'audit@sag.gob.cl', 'password': 'password123'},
        )

        conn = db._get_conn()
        log = conn.execute(
            "SELECT action, details FROM audit_logs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        conn.close()

        self.assertIsNotNone(log)
        self.assertEqual(log[0], 'register')
        self.assertIn('audit@sag.gob.cl', log[1])

    def test_profile_requires_valid_session(self):
        """/perfil exige una sesión válida y muestra la página del usuario."""
        # Crea el usuario en la base de datos de prueba y aprueba su estado.
        uid = self._create_approved_user('perfil@sag.gob.cl', 'password123')

        # Inyecta una sesión con ese usuario y accede a la página.
        with self.client.session_transaction() as sess:
            sess['user_id'] = uid
            sess['user_email'] = 'perfil@sag.gob.cl'

        response = self.client.get('/perfil')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Mi Perfil', response.data)

    def test_logout_clears_session(self):
        """El cierre de sesión limpia la sesión y redirige a /login."""
        uid = self._create_approved_user('logout@sag.gob.cl', 'password123')

        with self.client.session_transaction() as sess:
            sess['user_id'] = uid
            sess['user_email'] = 'logout@sag.gob.cl'

        response = self.client.get('/logout', follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/login', response.location)

        # La sesión debe haberse limpiado.
        with self.client.session_transaction() as sess:
            self.assertNotIn('user_id', sess)


if __name__ == '__main__':
    unittest.main()
