# Workflow: docs/07-application-workflow.md → "3. Dashboard Workflow"
from django.shortcuts import render
from apps.db.models import Topic
from apps.web.decorators import login_required_web


@login_required_web
def dashboard_view(request):
    topics = Topic.objects.filter(
        created_by=request.user, status='active'
    ).order_by('name')
    return render(request, 'web/dashboard.html', {'topics': topics})
