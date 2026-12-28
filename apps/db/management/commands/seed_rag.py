"""Seed a dummy unstructured topic with sample documents indexed in Qdrant."""
import os
import tempfile
from django.core.management.base import BaseCommand, CommandError
from django.core.files.base import ContentFile
from django.contrib.auth import get_user_model

from apps.db.models import Topic, Document
from apps.agents.vector_store import index_document

User = get_user_model()

SAMPLE_DOCS = [
    {
        "filename": "company_overview.txt",
        "content": """Nexight Technologies - Company Overview

Nexight Technologies is a data analytics platform company founded in 2023.
The company specializes in AI-powered data insights for enterprise customers.

Our mission is to make data accessible to everyone in the organization,
regardless of their technical background.

Key Products:
- D2i Platform: Conversational analytics with SQL and RAG agents
- Nexight Assistant: AI-powered document Q&A for knowledge bases
- Data Connector Hub: Unified access to Snowflake, PostgreSQL, and MySQL

Company Size: 50 employees
Headquarters: Singapore
Markets: APAC, EMEA, North America

Revenue in 2024: $12M ARR
Growth Rate: 150% year-over-year
Key Customers: Fortune 500 companies in financial services and manufacturing
""",
    },
    {
        "filename": "product_roadmap.txt",
        "content": """Product Roadmap - Q1-Q4 2025

Q1 2025 - Foundation
- Launch RAG agent with citation support
- Add Qdrant vector database integration
- Implement document chunking pipeline
- Release Django-based admin for document management

Q2 2025 - Scale
- Multi-tenant vector store isolation
- PDF and DOCX file parsing support
- Streaming responses for large documents
- Role-based access control for topics

Q3 2025 - Intelligence
- Multi-agent orchestration (SQL + RAG combined)
- Automated topic classification
- Smart routing between structured and unstructured queries
- Human-in-the-loop for complex analytical queries

Q4 2025 - Enterprise
- SSO integration (SAML, OIDC)
- Audit logging and compliance reports
- Self-hosted deployment option
- API access for third-party integrations

Priority Features:
1. Citation accuracy improvement
2. Faster embedding pipeline (batch processing)
3. Document versioning and change tracking
4. Cross-topic search capability
""",
    },
    {
        "filename": "engineering_handbook.txt",
        "content": """Engineering Handbook - Nexight

Tech Stack:
- Backend: Python 3.12, Django 5.1, FastAPI
- AI/ML: LangChain, LangGraph, OpenAI, Qdrant
- Frontend: React 19, TypeScript, Tailwind CSS
- Infrastructure: AWS (S3, SQS, DynamoDB), Docker, Kubernetes

Development Workflow:
1. Create feature branch from develop
2. Write code with tests
3. Submit merge request with description
4. Code review by at least 1 team member
5. CI/CD pipeline runs tests and linting
6. Merge to develop, then promote to main for release

Coding Standards:
- Python: Follow PEP 8, use type hints
- TypeScript: Strict mode, no any types
- Git commits: Conventional commits (feat:, fix:, chore:)
- Documentation: Update docs with every feature change

Team Structure:
- Platform Team: Backend services, AI agents, data pipeline
- Frontend Team: React UI, design system, accessibility
- Infrastructure Team: Cloud, DevOps, monitoring
- Data Team: Snowflake, analytics, data modeling

On-Call Rotation:
- Weekly rotation across Platform and Infrastructure teams
- Escalation path: On-call → Team Lead → Engineering Manager
- SLA: P1 incidents responded within 15 minutes
""",
    },
]


class Command(BaseCommand):
    help = "Seed a dummy unstructured topic with sample documents for RAG testing"

    def handle(self, *args, **options):
        user = User.objects.first()
        if not user:
            raise CommandError("No users yet. Run `python manage.py createsuperuser` first.")

        topic, created = Topic.objects.get_or_create(
            name="Knowledge Base",
            defaults={
                "description": "Company documents, handbooks, and product information",
                "kind": "unstructured",
                "status": "active",
                "created_by": user,
            },
        )
        if created:
            self.stdout.write(self.style.SUCCESS(f"Created topic: {topic.name}"))
        else:
            self.stdout.write(f"Topic already exists: {topic.name}")

        for doc_data in SAMPLE_DOCS:
            doc, doc_created = Document.objects.get_or_create(
                topic=topic,
                filename=doc_data["filename"],
                defaults={"status": "pending"},
            )
            if doc_created:
                doc.file.save(doc_data["filename"], ContentFile(doc_data["content"].encode()))
                self.stdout.write(f"  Created document: {doc_data['filename']}")
            else:
                self.stdout.write(f"  Document exists: {doc_data['filename']}")

            if doc.status != 'indexed':
                self.stdout.write(f"  Indexing {doc.filename}...")
                try:
                    index_document(doc)
                    self.stdout.write(self.style.SUCCESS(
                        f"  Indexed: {doc.filename} ({doc.chunk_count} chunks)"
                    ))
                except Exception as e:
                    self.stdout.write(self.style.ERROR(f"  Failed to index {doc.filename}: {e}"))

        self.stdout.write(self.style.SUCCESS("\nDone! Go to /dashboard/ and select 'Knowledge Base' topic."))
