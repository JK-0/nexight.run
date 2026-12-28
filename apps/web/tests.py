import re

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings

from apps.db.models import OTPToken

User = get_user_model()


@override_settings(ALLOWED_HOSTS=['testserver'], STORAGES={
    'default': {'BACKEND': 'django.core.files.storage.InMemoryStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class LoginTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = User.objects.create_superuser('root', 'root@example.com', 'correct-password')

    def request_code(self, email='root@example.com', ip='1.1.1.1'):
        self.client.post('/login/', {'email': email}, headers={'x-forwarded-for': ip})
        return re.search(r'code is: (\d{6})', mail.outbox[-1].body).group(1)

    def verify(self, code, ip='1.1.1.1'):
        self.client.post('/login/verify/', {'token': code}, headers={'x-forwarded-for': ip})
        return '_auth_user_id' in self.client.session

    def admin_login(self, username, password):
        self.client.post('/admin/login/', {'username': username, 'password': password})
        return '_auth_user_id' in self.client.session

    def test_admin_login_rejects_wrong_or_missing_password(self):
        for password in ('wrong', ''):
            self.assertFalse(self.admin_login('root@example.com', password))

    def test_admin_login_rejects_user_without_password(self):
        user = User(username='x', email='x@example.com', is_staff=True)
        user.set_unusable_password()
        user.save()
        self.assertFalse(self.admin_login('x@example.com', 'anything'))

    def test_admin_login_accepts_correct_password(self):
        self.assertTrue(self.admin_login('root@example.com', 'correct-password'))

    def test_code_login_works_once(self):
        code = self.request_code()
        self.assertTrue(self.verify(code))
        self.assertFalse(OTPToken.verify(self.admin, code))

    def test_guesses_are_limited_even_with_changing_ips(self):
        code = self.request_code()
        wrong = f"{(int(code) + 1) % 1_000_000:06d}"
        for i in range(OTPToken.MAX_ATTEMPTS):
            self.assertFalse(self.verify(wrong, ip=f'10.0.0.{i}'))
        self.assertFalse(self.verify(code, ip='10.0.1.1'))

    def test_code_requests_are_limited_even_with_changing_ips(self):
        for i in range(OTPToken.MAX_PER_HOUR + 5):
            self.client.post('/login/', {'email': 'root@example.com'},
                             headers={'x-forwarded-for': f'10.0.0.{i}'})
        self.assertEqual(len(mail.outbox), OTPToken.MAX_PER_HOUR)

    def test_forged_forwarded_address_is_ignored(self):
        for i in range(8):
            self.client.post('/login/', {'email': 'new@example.com'},
                             headers={'x-forwarded-for': f'10.0.0.{i}, 9.9.9.9'})
        self.assertEqual(len(mail.outbox), 5)
