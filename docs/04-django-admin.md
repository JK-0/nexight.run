# 04 — Django Admin (Product Administration)

## Overview

Django Admin (`/admin/`) is used for product administration. It provides full CRUD for models, user management, and OTP token monitoring.

## Access

- **URL:** `/admin/`
- **Auth:** Django superuser required (`is_staff=True` + `is_superuser=True`)
- **Login:** Uses Django's built-in admin login (username + password)

## Registered Models

### OTPToken (`apps/db/admin.py`)

| Column | Description |
|--------|-------------|
| User | The user this OTP belongs to |
| Token | 6-digit code (readonly) |
| Created at | When generated |
| Is used | Whether it's been consumed |
| Is expired | Computed: `not is_valid()` |

**Filters:** `is_used`
**Readonly fields:** `token`, `created_at`, `expires_at`

## Customization

```python
admin.site.site_header = "Nexight Admin"
admin.site.site_title = "Nexight"
admin.site.index_title = "Product Administration"
```

## Creating a Superuser

```bash
cd Nexight
uv run python manage.py createsuperuser
```

## OTP Login for Superusers

When a superuser logs in via `/login/` (OTP flow), they are redirected to `/admin/` instead of `/dashboard/`. This is handled in `apps/web/views/auth.py → login_verify()`:

```python
if user.is_superuser:
    return redirect('/admin/')
return redirect('dashboard')
```
