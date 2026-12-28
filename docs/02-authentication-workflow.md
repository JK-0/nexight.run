# 02 — Authentication Workflow

## Overview

Nexight uses **passwordless OTP authentication**. Users sign in with their email address — no password required. A 6-digit code is sent via email and verified to establish a Django session.

## Flow Diagram

```
┌──────────────┐       ┌──────────────┐       ┌──────────┐
│   Browser    │       │    Django    │       │  Email   │
└──────┬───────┘       └──────┬───────┘       └────┬─────┘
       │                      │                     │
       │  GET /login/         │                     │
       │─────────────────────>│                     │
       │  ← login.html        │                     │
       │    (step: email)     │                     │
       │                      │                     │
       │  POST /login/        │                     │  Step 1: Request OTP
       │  { email }           │                     │  ─────────────────
       │─────────────────────>│                     │
       │                      │  [1] Rate limit     │
       │                      │  [2] Get/create user│
       │                      │  [3] Generate OTP   │
       │                      │  [4] Send email     │
       │                      │────────────────────>│
       │                      │  [5] Store user_id  │
       │                      │      in session     │
       │                      │                     │
       │  ← redirect          │                     │
       │    /login/verify/    │                     │
       │                      │                     │
       │  GET /login/verify/  │                     │
       │─────────────────────>│                     │
       │  ← login.html        │                     │
       │    (step: otp)       │                     │
       │                      │                     │
       │  POST /login/verify/ │                     │  Step 2: Verify OTP
       │  { token }           │                     │  ─────────────────
       │─────────────────────>│                     │
       │                      │  [1] Rate limit     │
       │                      │  [2] Find user      │
       │                      │  [3] Validate OTP   │
       │                      │  [4] Mark used      │
       │                      │  [5] Django login() │
       │                      │                     │
       │  ← redirect          │                     │
       │    /dashboard/       │                     │
       │    (or /admin/)      │                     │
```

## Step-by-Step

### Step 1: Request OTP

**URL:** `POST /login/`
**View:** `apps/web/views/auth.py → login_view()`
**Form:** `apps/web/forms.py → EmailForm`

1. User submits email address
2. Rate limit check: max 5 requests per IP+email per 10 minutes
3. Get or create Django User (new users get `set_unusable_password()`)
4. Create `OTPToken` model instance (6-digit random code, 10-min expiry)
5. Send email via `django.core.mail.send_mail()`
   - Default: SMTP via Resend
   - Local: prints to the terminal when `EMAIL_BACKEND` is the console backend
6. Store `otp_user_id` and `otp_email` in Django session
7. Redirect to `/login/verify/`
8. On failure: delete OTP (and user if newly created)

### Step 2: Verify OTP

**URL:** `POST /login/verify/`
**View:** `apps/web/views/auth.py → login_verify()`
**Form:** `apps/web/forms.py → OTPForm`

1. Read `otp_user_id` from session (redirect to /login/ if missing)
2. User submits 6-digit code
3. Rate limit check: max 10 attempts per IP+user per 10 minutes
4. Look up user, find latest unused OTP
5. Count the attempt, unless the code is used, expired or out of attempts
6. Compare submitted token with stored token
7. Mark OTP as used (`is_used = True`)
8. Call `login(request, user, backend='apps.db.backends.EmailBackend')`
9. Clear session OTP data
10. Redirect: superusers → `/admin/`, others → `/dashboard/`

### Step 3: Logout

**URL:** `POST /logout/`
**View:** `apps/web/views/auth.py → logout_view()`

1. Call Django `logout(request)` (clears session)
2. Redirect to `/` (landing page)

## Models

### OTPToken (`apps/db/models.py`)

| Field | Type | Description |
|-------|------|-------------|
| `user` | FK → User | The user this OTP belongs to |
| `token` | CharField(6) | 6-digit code (auto-generated on save) |
| `created_at` | DateTimeField | When the OTP was created |
| `expires_at` | DateTimeField | `created_at + 10 minutes` |
| `is_used` | BooleanField | Set to True after successful verification |
| `attempts` | PositiveSmallIntegerField | Guesses made against this code (5 at most) |

**Methods:**
- `is_valid()` → not used, not expired, and fewer than 5 attempts
- `OTPToken.verify(user, token)` → counts the attempt, checks the latest code, and uses it up
- `OTPToken.limit_reached(user)` → 10 codes were already requested in the last hour

## Email Backend (`apps/db/backends.py`)

Lets staff sign in at `/admin/login/` with their email address and **password**.
Django tries every backend for each `authenticate()` call, so each one must
verify the password. The code-based login doesn't call `authenticate()`: it
checks the code with `OTPToken.verify()` and names this backend in `login()`.

## Rate Limiting

| Limit | Applies to | Stored in |
|--------|-------------|--------|
| 5 guesses | Each code | Database |
| 10 codes an hour | Each user | Database |
| 5 code requests in 10 minutes | Each IP and email | Memory, per process |
| 10 guesses in 10 minutes | Each IP and user | Memory, per process |

The database limits are the security boundary: they don't depend on the visitor's
address, and they hold across processes and restarts. The client address is the
last entry in `X-Forwarded-For`, which the ingress adds; earlier entries can be forged.

## Email Configuration

| Environment | Backend | Behavior |
|-------------|---------|----------|
| Local (`EMAIL_BACKEND` set to the console backend, as in `.env.example`) | `console.EmailBackend` | OTP code printed to terminal |
| Default | SMTP (Resend) | Real email sent to user |

## Security Notes

- OTPs expire after 10 minutes
- Each OTP can only be used once (`is_used` flag)
- Guesses are limited per code and codes per user, in the database
- New users auto-created with unusable password (can't login with password)
- Session data cleared after successful login
- Failed email delivery rolls back OTP and user creation
