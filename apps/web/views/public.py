# Workflow: docs/07-application-workflow.md → "1. Landing Page Workflow"
import logging

from django.conf import settings
from django.core.mail import EmailMessage
from django.http import HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

logger = logging.getLogger(__name__)


# Per-page SEO copy — single source of truth for <title> and meta/OG
# description on the public, indexable pages. Consumed via _seo() below and
# rendered by templates/web/base.html. "{site}" is filled with SITE_NAME so
# the brand stays configurable. Keep descriptions ~150–160 chars.
PAGE_SEO = {
    'landing': {
        'title': '{site} — Chat with all your data',
        'description': (
            'Connect 14+ databases and tools or upload your documents, then ask '
            'in plain English. {site} writes the SQL, finds the passages, and '
            'answers with insights.'
        ),
    },
    'how_it_works': {
        'title': 'How it works — {site}',
        'description': (
            'See how {site} turns a data source into answers in three steps: '
            'connect a database or upload files, create a topic with context, '
            'then ask in plain English.'
        ),
    },
    'solutions': {
        'title': 'Solutions — {site}',
        'description': (
            'Use {site} as a hosted product, or have it customised, self-hosted, '
            'and white-labeled for your team. Your data stays yours and is never '
            'used to train models.'
        ),
    },
    'faq': {
        'title': 'FAQ — {site}',
        'description': (
            'Answers to common questions about {site}: supported data sources, '
            'document Q&A, data privacy, whether you need to know SQL, and '
            'passwordless sign-in.'
        ),
    },
    'privacy': {
        'title': 'Privacy — {site}',
        'description': (
            'How {site} collects, stores, and processes your data. Connections, '
            'documents, and chats are scoped to your account and never used to '
            'train models.'
        ),
    },
    'security': {
        'title': 'Security — {site}',
        'description': (
            "{site}'s approach to security: scoped access, least-privilege "
            'read-only connections, encrypted storage, and self-hosted '
            'deployment options.'
        ),
    },
    'terms': {
        'title': 'Terms — {site}',
        'description': (
            'The terms and conditions governing your use of the {site} data '
            'analytics platform.'
        ),
    },
    'contact': {
        'title': 'Contact — {site}',
        'description': (
            'Get in touch with the {site} team — questions, demos, custom '
            'connectors, or self-hosted and white-label deployments.'
        ),
    },
}


# FAQ content — single source for both the visible accordion (faq.html) and
# the FAQPage structured data, so the two can never drift out of sync.
FAQ_ITEMS = [
    {
        'q': 'Do I need to know SQL?',
        'a': ('No. You ask in plain English and the agent generates, runs, and '
              'explains the SQL for you. The query it used is shown alongside '
              'the answer if you want to see it.'),
    },
    {
        'q': 'Which data sources can I connect?',
        'a': ('PostgreSQL, MySQL, Snowflake, Azure SQL, BigQuery, MongoDB, '
              'Cosmos DB, DynamoDB, Firestore, Firebase Realtime DB, Qdrant, '
              'Jira, CloudWatch, and Tableau. SQL databases power "structured" '
              'topics directly; the rest are reached through live tools.'),
    },
    {
        'q': 'Can I ask questions about my own documents?',
        'a': ('Yes. Create a "Documents" topic, upload files, and they are '
              'chunked, embedded, and indexed for semantic search. Answers cite '
              'the source files, and you can replace or re-index any document '
              'later.'),
    },
    {
        'q': 'Does the AI change my data?',
        'a': ('Queries are read-oriented — the agent is built to read and '
              'analyze, not to modify your sources. We still recommend '
              'connecting with a least-privilege, read-only account.'),
    },
    {
        'q': 'How is my data kept private?',
        'a': ('Connections, topics, documents, and chats are scoped to your '
              'account. See our Privacy and Security pages for details on '
              'storage and processing.'),
    },
    {
        'q': 'How do I sign in?',
        'a': ('Passwordless. Enter your email and we send a one-time code — '
              'nothing to remember or reset.'),
    },
]


def _seo(page):
    """SEO context (title + description) for a public page, from PAGE_SEO."""
    meta = PAGE_SEO[page]
    return {
        'meta_title': meta['title'].format(site=settings.SITE_NAME),
        'meta_description': meta['description'].format(site=settings.SITE_NAME),
    }


def landing(request):
    return render(request, 'web/public/landing.html',
                  {'active_page': 'landing', **_seo('landing')})


def faq(request):
    return render(request, 'web/public/faq.html',
                  {'active_page': 'faq', 'faq_items': FAQ_ITEMS, **_seo('faq')})


def robots_txt(request):
    """robots.txt — allow public pages, disallow private areas, point to sitemap."""
    content = (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /admin/\n"
        "Disallow: /dashboard/\n"
        "Disallow: /connections/\n"
        "Disallow: /topics/\n"
        "Disallow: /chat/\n"
        "Disallow: /login/\n"
        f"Sitemap: {settings.SITE_URL}/sitemap.xml\n"
    )
    return HttpResponse(content, content_type='text/plain')


# Static marketing pages. site_name & site_url come from
# core.context_processors.site_context; _seo() adds the per-page title/description.
def _page(template, active):
    def view(request):
        return render(request, template, {'active_page': active, **_seo(active)})
    return view


how_it_works = _page('web/public/how_it_works.html', 'how_it_works')
solutions = _page('web/public/solutions.html', 'solutions')
privacy = _page('web/public/privacy.html', 'privacy')
security = _page('web/public/security.html', 'security')
terms = _page('web/public/terms.html', 'terms')


@require_http_methods(['GET', 'POST'])
def contact(request):
    """Contact form: validate, email the support inbox, show a confirmation."""
    ctx = {'active_page': 'contact', **_seo('contact')}
    if request.method == 'POST':
        data = {k: request.POST.get(k, '').strip() for k in ('name', 'email', 'subject', 'message')}
        errors = {}
        if not data['name']:
            errors['name'] = 'Your name is required.'
        if '@' not in data['email']:
            errors['email'] = 'A valid email address is required.'
        if not data['subject']:
            errors['subject'] = 'Please enter a subject.'
        if not data['message']:
            errors['message'] = 'Message cannot be empty.'
        if errors:
            return render(request, 'web/public/contact.html', {**ctx, 'errors': errors, 'form': data})

        try:
            EmailMessage(
                subject=f"[Contact] {data['subject']}",
                body=f"From: {data['name']} <{data['email']}>\n\n{data['message']}",
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[settings.SUPPORT_EMAIL],
                reply_to=[data['email']],
            ).send(fail_silently=False)
        except Exception:
            logger.exception("Contact form email failed")
        return render(request, 'web/public/contact.html', {**ctx, 'sent': True})

    return render(request, 'web/public/contact.html', ctx)
