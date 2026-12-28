# Docs: docs/02-authentication-workflow.md → "Email Backend" section
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend

User = get_user_model()


class EmailBackend(ModelBackend):
    """Email + password login (used by /admin/login/).

    Every backend is tried for every authenticate() call, so this must verify
    the password. The code-based login doesn't call authenticate(): login_verify
    checks the code itself and passes this backend to login().
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        if not username or not password:
            return None
        # filter(): emails aren't unique in Django's User model.
        for user in User.objects.filter(email__iexact=username):
            if user.check_password(password) and self.user_can_authenticate(user):
                return user
        return None
