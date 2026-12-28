# Workflow: docs/05-url-routes.md
# Workflow: docs/07-application-workflow.md → "File Map"
from django.contrib.sitemaps.views import sitemap
from django.urls import path

from .sitemaps import StaticViewSitemap
from .views import auth, dashboard, public, chat, connections, topics

_sitemaps = {'static': StaticViewSitemap}

urlpatterns = [
    path('', public.landing, name='landing'),

    # Marketing / informational pages
    path('how-it-works/', public.how_it_works, name='how_it_works'),
    path('solutions/', public.solutions, name='solutions'),
    path('faq/', public.faq, name='faq'),
    path('privacy/', public.privacy, name='privacy'),
    path('security/', public.security, name='security'),
    path('terms/', public.terms, name='terms'),
    path('contact/', public.contact, name='contact'),

    # SEO — sitemap.xml (from sitemaps.py) and robots.txt (points crawlers at it)
    path('sitemap.xml', sitemap, {'sitemaps': _sitemaps},
         name='django.contrib.sitemaps.views.sitemap'),
    path('robots.txt', public.robots_txt, name='robots_txt'),
    path('login/', auth.login_view, name='login'),
    path('login/verify/', auth.login_verify, name='otp_verify'),
    path('logout/', auth.logout_view, name='logout'),
    path('dashboard/', dashboard.dashboard_view, name='dashboard'),

    # Connections (private per owner)
    path('connections/', connections.connection_list, name='connection_list'),
    path('connections/new/', connections.connection_create, name='connection_create'),
    path('connections/<int:pk>/edit/', connections.connection_edit, name='connection_edit'),
    path('connections/<int:pk>/delete/', connections.connection_delete, name='connection_delete'),

    # Topics (private per creator)
    path('topics/new/', topics.topic_create, name='topic_create'),
    path('topics/tables/', topics.topic_tables, name='topic_tables'),
    path('topics/connections/', topics.topic_connections, name='topic_connections'),
    path('topics/<int:pk>/', topics.topic_detail, name='topic_detail'),
    path('topics/<int:pk>/update/', topics.topic_update, name='topic_update'),
    path('topics/<int:pk>/connection/', topics.topic_connection_update, name='topic_connection_update'),
    path('topics/<int:pk>/documents/', topics.document_upload, name='document_upload'),
    path('topics/<int:pk>/documents/<int:doc_id>/replace/', topics.document_replace, name='document_replace'),
    path('topics/<int:pk>/delete/', topics.topic_delete, name='topic_delete'),

    path('chat/<int:topic_id>/', chat.chat_panel, name='chat_panel'),
    path('chat/<int:topic_id>/send/', chat.send_message, name='send_message'),
    path('chat/<int:topic_id>/new-thread/', chat.new_thread, name='new_thread'),
    path('chat/<int:topic_id>/thread/<int:thread_id>/', chat.switch_thread, name='switch_thread'),
]
