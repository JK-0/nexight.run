# Workflow: docs/05-url-routes.md → "Sitemap & robots.txt"
"""Sitemap for the public marketing pages."""
import datetime

from django.contrib.sitemaps import Sitemap
from django.urls import reverse

# Date of the last significant content update — bump when public copy changes.
_LAST_UPDATED = datetime.date(2026, 5, 24)

_PAGE_CONFIG = {
    # url_name: (priority, changefreq)
    'landing':       (1.0, 'weekly'),
    'how_it_works':  (0.9, 'monthly'),
    'solutions':     (0.9, 'monthly'),
    'faq':           (0.8, 'monthly'),
    'contact':       (0.7, 'yearly'),
    'security':      (0.7, 'yearly'),
    'privacy':       (0.5, 'yearly'),
    'terms':         (0.5, 'yearly'),
}


class StaticViewSitemap(Sitemap):
    """All public marketing pages with per-page priority and lastmod."""

    def items(self):
        return list(_PAGE_CONFIG.keys())

    def priority(self, item):
        return _PAGE_CONFIG[item][0]

    def changefreq(self, item):
        return _PAGE_CONFIG[item][1]

    def location(self, item):
        return reverse(item)

    def lastmod(self, item):
        return _LAST_UPDATED
