# 05 — URL Routes

## Route Map

| Path | View | Template | Auth Required | Description |
|------|------|----------|:---:|-------------|
| `/` | `public.landing` | `public/landing.html` | No | Marketing landing page |
| `/sitemap.xml` | `contrib.sitemaps` (`StaticViewSitemap`) | — (XML) | No | SEO sitemap of public pages |
| `/robots.txt` | `public.robots_txt` | — (text) | No | Crawler rules, points to sitemap |
| `/login/` | `auth.login_view` | `auth/login.html` (email step) | No | OTP Step 1: enter email |
| `/login/verify/` | `auth.login_verify` | `auth/login.html` (otp step) | No | OTP Step 2: enter code |
| `/logout/` | `auth.logout_view` | — (redirect to `/`) | Yes | Clear session, redirect |
| `/dashboard/` | `dashboard.dashboard_view` | `dashboard.html` | Yes | User home page |
| `/admin/` | Django Admin | Built-in | Superuser | Product administration |

## URL Configuration

### Root (`core/urls.py`)

```python
urlpatterns = [
    path('admin/', admin.site.urls),     # Django Admin
    path('', include('apps.web.urls')),   # All web routes
]
```

### Web App (`apps/web/urls.py`)

```python
urlpatterns = [
    path('', public.landing, name='landing'),
    path('login/', auth.login_view, name='login'),
    path('login/verify/', auth.login_verify, name='otp_verify'),
    path('logout/', auth.logout_view, name='logout'),
    path('dashboard/', dashboard.dashboard_view, name='dashboard'),
]
```

## Named URLs

Use `{% url 'name' %}` in templates:

| Name | Resolves to |
|------|-------------|
| `landing` | `/` |
| `login` | `/login/` |
| `otp_verify` | `/login/verify/` |
| `logout` | `/logout/` |
| `dashboard` | `/dashboard/` |

## Auth Guards

- `@login_required_web` — redirects to `/login/` if not authenticated
- Unauthenticated access to `/dashboard/` → 302 to `/login/`
- Already authenticated access to `/login/` → 302 to `/dashboard/`
