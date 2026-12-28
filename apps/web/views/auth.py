# Workflow: docs/02-authentication-workflow.md
# Workflow: docs/07-application-workflow.md → "2. Authentication Workflow"
import logging

from django.shortcuts import render, redirect
from django.contrib.auth import login, logout, get_user_model
from django.contrib import messages
from django.core.cache import cache
from django.core.mail import send_mail
from django.conf import settings

from apps.db.models import OTPToken
from apps.web.forms import EmailForm, OTPForm

User = get_user_model()
logger = logging.getLogger(__name__)


def _get_client_ip(request):
    # The ingress appends the real client address last; anything before it is
    # supplied by the client and can be forged.
    x_forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    return x_forwarded.split(',')[-1].strip() if x_forwarded else request.META.get('REMOTE_ADDR')


# Workflow: docs/02-authentication-workflow.md → "Rate Limiting"
def _check_rate_limit(key, max_attempts, window):
    count = cache.get(key, 0)
    if count >= max_attempts:
        return False
    cache.set(key, count + 1, window)
    return True


def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    form = EmailForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        email = form.cleaned_data['email']
        ip = _get_client_ip(request)

        if not _check_rate_limit(f"otp_req:{ip}:{email}", 5, 600):
            messages.error(request, "Too many attempts. Try again in 10 minutes.")
            return render(request, 'web/auth/login.html', {'form': form, 'step': 'email'})

        user, created = User.objects.get_or_create(
            email=email, defaults={'username': email}
        )
        if created:
            user.set_unusable_password()
            user.save()

        # Per user, in the database: the check above is per IP and per process.
        if OTPToken.limit_reached(user):
            messages.error(request, "Too many codes requested. Try again in an hour.")
            return render(request, 'web/auth/login.html', {'form': form, 'step': 'email'})

        otp = OTPToken(user=user)
        otp.save()

        try:
            send_mail(
                subject=f"Your {settings.SITE_NAME} login code",
                message=f"Your code is: {otp.token}\n\nExpires in 10 minutes.",
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[email],
            )
        except Exception:
            logger.exception("Failed to send OTP email to %s", email)
            otp.delete()
            if created:
                user.delete()
            messages.error(request, "Failed to send email. Please try again.")
            return render(request, 'web/auth/login.html', {'form': form, 'step': 'email'})

        request.session['otp_user_id'] = user.pk
        request.session['otp_email'] = email
        return redirect('otp_verify')

    return render(request, 'web/auth/login.html', {'form': form, 'step': 'email'})


def login_verify(request):
    user_id = request.session.get('otp_user_id')
    email = request.session.get('otp_email')
    if not user_id:
        return redirect('login')

    form = OTPForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        token = form.cleaned_data['token']
        ip = _get_client_ip(request)

        if not _check_rate_limit(f"otp_ver:{ip}:{user_id}", 10, 600):
            messages.error(request, "Too many attempts. Try again in 10 minutes.")
            return render(request, 'web/auth/login.html', {'form': form, 'step': 'otp', 'email': email})

        try:
            user = User.objects.get(pk=user_id)
            if user.is_active and OTPToken.verify(user, token):
                login(request, user, backend='apps.db.backends.EmailBackend')
                request.session.pop('otp_user_id', None)
                request.session.pop('otp_email', None)

                if user.is_superuser:
                    return redirect('/admin/')
                return redirect('dashboard')
            else:
                messages.error(request, "Invalid or expired code. After 5 wrong tries, request a new one.")
        except User.DoesNotExist:
            messages.error(request, "Something went wrong. Please try again.")
            return redirect('login')

    return render(request, 'web/auth/login.html', {'form': form, 'step': 'otp', 'email': email})


def logout_view(request):
    logout(request)
    return redirect('landing')
