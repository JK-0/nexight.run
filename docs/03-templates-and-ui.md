# 03 — Templates & UI

## Overview

The frontend uses **Django templates** with **Tailwind CSS (CDN)** for styling and **Alpine.js** for interactivity. No build step required.

## Template Hierarchy

```
templates/web/
├── base.html              ← Authenticated pages extend this
├── base_auth.html         ← Login pages extend this
├── dashboard.html         ← extends base.html
├── auth/
│   └── login.html         ← extends base_auth.html
├── public/
│   └── landing.html       ← extends base.html
└── includes/
    ├── header.html        ← included in base.html
    ├── footer.html        ← included in base.html
    └── messages.html      ← included in both bases
```

## Base Templates

### `base.html` — Authenticated Layout

Used for: dashboard, topics, chat, connections (all logged-in pages).

**Structure:**
```
┌─────────────────────────────────────┐
│ header.html (sticky dark nav)       │
├─────────────────────────────────────┤
│ messages.html (toasts)              │
├─────────────────────────────────────┤
│                                     │
│  {% block content %}                │
│                                     │
├─────────────────────────────────────┤
│ footer.html                         │
└─────────────────────────────────────┘
```

**Loads:**
- Tailwind CSS via CDN (with custom color config)
- Alpine.js v3 (deferred)

**Tailwind Config:**
```javascript
colors: {
    primary: { 50–900 blue shades, 600: '#2563eb' },
    dark: { 800: '#1e293b', 900: '#0f172a' }
}
```

### `base_auth.html` — Minimal Centered Layout

Used for: login, OTP verification.

**Structure:**
```
┌─────────────────────────────────────┐
│                                     │
│         [Nexight Logo]              │
│                                     │
│    ┌─────────────────────────┐      │
│    │ messages.html            │      │
│    │ {% block content %}      │      │
│    └─────────────────────────┘      │
│                                     │
└─────────────────────────────────────┘
```

Max-width: 448px (`max-w-md`), vertically centered.

## Components (includes/)

### `header.html`

- Sticky top (`sticky top-0 z-50`)
- Dark background (`bg-dark-900`)
- Logo: "**Nex**ight" (Nex in primary-500, ight in white)
- Auth state-aware:
  - Authenticated: Dashboard link + user dropdown (Alpine.js)
  - Unauthenticated: "Sign in" button
- Dropdown: Alpine.js `x-data="{ open: false }"` with `@click.away`

### `footer.html`

- White background with top border
- Copyright with dynamic year (`{% now "Y" %}`)
- Site name from context

### `messages.html`

- Renders Django `messages` framework alerts
- Color-coded: error (red), success (green), info (blue)
- Auto-dismiss after 5 seconds (Alpine.js `x-init="setTimeout()"`)

## Pages

### Login (`auth/login.html`)

Two-step form using `{% if step == 'email' %}` / `{% elif step == 'otp' %}`:

**Step 1 — Email:**
- Heading: "Sign in"
- Subtext: "No password required. We'll send you a code."
- Email input (full-width, rounded)
- "Send Code" button (primary)

**Step 2 — OTP:**
- Heading: "Enter code"
- Subtext: "Sent to **email@example.com**"
- 6-digit input (centered, large tracking, numeric inputmode)
- "Verify" button + "Resend code" link

### Dashboard (`dashboard.html`)

- Max-width container (`max-w-5xl`)
- 2-column grid (responsive: 1 col mobile, 2 col desktop)
- Profile card: avatar (first letter), email
- Quick links card: placeholder for future features

### Landing (`public/landing.html`)

- Full-width hero section
- Large heading + subtitle
- Conditional CTA button (authenticated → Dashboard, else → Sign in)

## Styling Conventions

| Element | Classes |
|---------|---------|
| Card | `bg-white rounded-xl shadow-sm border border-gray-200 p-6` |
| Primary button | `bg-primary-600 hover:bg-primary-700 text-white py-3 rounded-lg font-medium transition` |
| Input | `w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500` |
| Page heading | `text-2xl font-bold text-gray-900 mb-6` |
| Section max-width | `max-w-5xl mx-auto px-4` |
| Grid | `grid grid-cols-1 md:grid-cols-2 gap-6` |

## Alpine.js Patterns

```html
<!-- Dropdown -->
<div x-data="{ open: false }" @click.away="open = false">
    <button @click="open = !open">Trigger</button>
    <div x-show="open" x-transition>Content</div>
</div>

<!-- Auto-dismiss toast -->
<div x-data="{ show: true }" x-show="show"
     x-init="setTimeout(() => show = false, 5000)">
    Message text
</div>
```
