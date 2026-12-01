import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient


ORIGIN = 'https://leads.example.test'
USERNAME = 'test-workbench'
PASSWORD = 'temporary-test-password-1'


class DeploymentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp_dir = cls.enterClassContext(tempfile.TemporaryDirectory())
        data = Path(temp_dir)
        cls.enterClassContext(patch.dict(os.environ, {
            'WORKBENCH_PUBLIC_ORIGIN': ORIGIN,
            'WORKBENCH_DATA_DIR': temp_dir,
            'WORKBENCH_AUTH_DB': str(data / 'auth.sqlite3'),
            'WORKBENCH_AI_DB': str(data / 'writing.sqlite3'),
            'DEEPSEEK_API_KEY': 'test-only',
        }))

        from backend.auth import create_account, initialize_auth
        from backend.server import app

        cls.app = app
        initialize_auth()
        create_account(USERNAME, PASSWORD)

    def client(self, base_url=ORIGIN):
        return TestClient(self.app, base_url=base_url, follow_redirects=False)

    def login(self, client, password=PASSWORD, origin=ORIGIN):
        return client.post(
            '/api/auth/login',
            json={'username': USERNAME, 'password': password},
            headers={'Origin': origin},
        )

    def test_reverse_proxy_login_and_permissions(self):
        with self.client() as client:
            self.assertEqual(client.get('/healthz').status_code, 204)
            for path in ('/', '/index.html', '/login.html', '/login/'):
                response = client.get(path)
                self.assertEqual(response.status_code, 303)
                self.assertEqual(response.headers['location'], '/login')
            login_page = client.get('/login').text
            self.assertIn('class="login-layout"', login_page)
            self.assertEqual(login_page.count('id="workbenchLoginForm"'), 1)
            self.assertEqual(client.get('/login.js').status_code, 200)
            for path, media_type in (
                ('/login.css', 'text/css'),
                ('/login-background-wide.webp', 'image/webp'),
                ('/login-background-night.webp', 'image/webp'),
            ):
                with self.subTest(path=path):
                    asset = client.get(path)
                    self.assertEqual(asset.status_code, 200)
                    self.assertEqual(asset.headers['content-type'].split(';')[0], media_type)
            logo = client.get('/juguang-logo.png')
            self.assertEqual(logo.status_code, 200)
            self.assertEqual(logo.headers['content-type'], 'image/png')
            for path in ('/company-data.js', '/app.js', '/api/ai-writing/status'):
                self.assertEqual(client.get(path).status_code, 401)
            self.assertEqual(self.login(client, origin='https://other.example.test').status_code, 403)
            self.assertEqual(self.login(client, password='incorrect-password').status_code, 401)
            self.assertEqual(client.get('/healthz', headers={'Host': 'other.example.test'}).status_code, 400)

        # Caddy terminates HTTPS and forwards HTTP to Uvicorn.
        with self.client(base_url='http://leads.example.test') as client:
            response = self.login(client)
            self.assertEqual(response.status_code, 204)
            cookie = response.headers['set-cookie'].lower()
            for attribute in ('secure', 'httponly', 'samesite=strict'):
                self.assertIn(attribute, cookie)
            token = client.cookies['workbench_session']

        with self.client() as client:
            client.cookies.set('workbench_session', token)
            self.assertIn('btnFetch', client.get('/').text)
            self.assertEqual(client.get('/company-data.js').status_code, 200)
            self.assertTrue(client.get('/api/ai-writing/status').json()['configured'])
            self.assertEqual(client.get('/.env').status_code, 404)
            self.assertEqual(client.get('/openapi.json').status_code, 404)
            self.assertEqual(client.post('/api/auth/logout', headers={'Origin': ORIGIN}).status_code, 204)
            self.assertEqual(client.get('/api/auth/session').status_code, 401)

    def test_data_survives_restart(self):
        with self.client() as client:
            self.assertEqual(self.login(client).status_code, 204)
            result = client.post(
                '/api/ai-writing/drafts',
                json={'subject': '测试主题', 'body': '测试正文', 'options': {}},
                headers={'Origin': ORIGIN},
            )
            self.assertEqual(result.status_code, 201)
            draft_id = result.json()['id']
            token = client.cookies['workbench_session']

        with self.client() as client:
            client.cookies.set('workbench_session', token)
            drafts = client.get('/api/ai-writing/drafts').json()
            self.assertIn(draft_id, {draft['id'] for draft in drafts})

    def test_reset_revokes_old_sessions(self):
        from backend.auth import replace_account

        with self.client() as client:
            self.assertEqual(self.login(client).status_code, 204)
            new_password = 'temporary-test-password-2'
            replace_account(USERNAME, new_password)
            try:
                self.assertEqual(client.get('/api/auth/session').status_code, 401)
                self.assertEqual(self.login(client).status_code, 401)
                self.assertEqual(self.login(client, password=new_password).status_code, 204)
            finally:
                replace_account(USERNAME, PASSWORD)
