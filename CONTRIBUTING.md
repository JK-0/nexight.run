# Contributing to Nexight

Thanks for your interest! This guide covers the setup, the code layout and what a pull request should include. For how the product works, see the [product manual](docs/MANUAL.md).

## Development setup

Follow [Run locally](README.md#run-locally). The example settings use SQLite and print login codes in the terminal, so you only need a key for the features you work on.

Before opening a pull request, run:

```bash
uv run python manage.py check
uv run python manage.py makemigrations --check --dry-run
DATABASE_URL= uv run python manage.py test
```

The blank `DATABASE_URL` makes the tests use a local SQLite database. Tests only cover sign-in so far, so describe how you tested your change. More tests are welcome.

## Never commit secrets

- Put local settings in `.env`, which is git-ignored.
- When you add a setting, add it to `.env.example` with a blank or harmless value.
- If production needs it, add it to `.github/workflows/deploy.yml` as a GitHub **secret** if it's sensitive, or a **variable** if it isn't. Workflow logs are public, and variables aren't masked in them.
- If you commit a secret by accident, revoke it. Removing it in a later commit isn't enough.

## Project layout

```
core/                 Django settings and root URLs
apps/
├── db/               Models, admin, migrations and management commands
├── web/              Views, forms and URLs for the site
└── agents/           SQL, RAG and MCP agents, model catalog, connector definitions
mcpserver/            MCP server: one module per service in tools/
templates/web/        Django templates (Tailwind, HTMX, Alpine.js; no build step)
static/               Favicon and social image
docs/                 Product manual and detailed guides
.github/workflows/    deploy.yml and free-tier-guard.yml
```

## Common changes

### Add a chat model

Add its OpenRouter ID to `MODEL_CATALOG` in `apps/agents/model_catalog.py`. Choose models that support tool calling, because MCP topics depend on it.

### Add a connector

1. Add a module in `mcpserver/tools/` with a `register(mcp)` function, and register it in `mcpserver/tools/__init__.py`. Return at most 100 rows, and call `assert_read_only` for query languages.
2. Add its fields to `CONNECTION_SPEC` in `apps/agents/connectors.py`. The form and the credential mapping are built from it.
3. Add the name to the defaults in `apps/db/management/commands/runmcp.py` and `mcpserver/server.py`.
4. Run `makemigrations`, because the connection types are model choices.
5. Document it in `docs/09-database-mcp-connectors.md`.

### Change a model

Commit the migration with the change. The pipeline applies migrations before the new version starts, so keep them compatible with the version that is still running.

## Deployment

**Merging to `master` deploys to production.** Changes that only touch Markdown, `docs/`, `LICENSE`, `.env.example` or `FUNDING.yml` don't. Pull requests don't run the pipeline and never see its secrets.

## Pull requests

- Keep each pull request to one change, and say what it does and why.
- Update the docs if you change something users or self-hosters see.
- If you change what data is stored or shared, update the privacy and security pages in `templates/web/public/` too.
- By contributing, you agree that your work is released under the project's [MIT license](LICENSE).

## Reporting bugs and security issues

Open an [issue](https://github.com/JK-0/nexight.run/issues) for bugs and ideas. Include the steps, what you expected and what happened.

**Don't open a public issue for a security problem.** Use the [contact page](https://nexight.run/contact/) instead.
