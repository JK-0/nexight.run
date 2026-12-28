# 08 — Azure deployment

How to run your own copy of Nexight on Azure Container Apps, deployed by GitHub Actions. For how the parts fit together, see the [product manual](MANUAL.md).

| Part | Name | Type | Role |
|---|---|---|---|
| A | `nexight-web` | Container App, public, port 8000 | Django site |
| B | `nexight-mcp` | Container App, public, port 8080 | MCP server |
| C | `nexight-daily-report` | Scheduled job, 02:30 UTC | Usage and traffic email |

All three run the same private image. `RUN_MODE` selects the role: `mcp`, `report`, or unset for the web app.

> **Cost:** you need a pay-as-you-go subscription. Usage beyond the monthly free allowance is billed. See [staying in the allowance](MANUAL.md#staying-in-the-azure-allowance).

## 1. Create the external services

| Service | You need |
|---|---|
| PostgreSQL with SSL, such as [Neon](https://neon.tech) | Connection URL |
| [Resend](https://resend.com) | API key and a verified sender domain |
| [Backblaze B2](https://www.backblaze.com/cloud-storage) | Private bucket and an application key limited to it |
| [Qdrant Cloud](https://cloud.qdrant.io) | Cluster URL and API key |
| [OpenRouter](https://openrouter.ai) | API key, for chat |
| [OpenAI](https://platform.openai.com) | API key, for embeddings |

The B2 region is set by `AWS_S3_REGION_NAME` in `core/settings.py`. Change it if your bucket isn't in `us-east-005`.

## 2. Let GitHub deploy to Azure

This uses OpenID Connect, so no Azure password is stored.

1. In Microsoft Entra ID, open **App registrations → New registration**, and create an app such as `nexight-gh-deploy`.
2. In the app, open **Certificates & secrets → Federated credentials → Add credential**. Choose **GitHub Actions deploying Azure resources**, then enter your organization, your repository, entity type **Branch**, and branch `master`.
3. In your subscription, open **Access control (IAM) → Add role assignment**, and give the app the **Contributor** role. It needs the subscription scope because the pipeline creates the resource group.

The credential's subject must match what GitHub sends exactly, or the Azure login step fails. Repositories created recently include numeric IDs in it. To see yours, run:

```bash
gh api repos/OWNER/REPO/actions/oidc/customization/sub --jq .sub_claim_prefix
```

The subject is that value followed by `:ref:refs/heads/master`. If the portal's form doesn't produce it, choose **Other issuer**, set the issuer to `https://token.actions.githubusercontent.com`, and enter the subject yourself.

## 3. Add the settings to GitHub

In the repository, open **Settings → Secrets and variables → Actions**. The [configuration reference](MANUAL.md#8-configuration-reference) lists what each setting does.

**Secrets**

```
AZURE_CLIENT_ID    AZURE_TENANT_ID    AZURE_SUBSCRIPTION_ID    GHCR_PULL_TOKEN
SECRET_KEY         DATABASE_URL       RESEND_API_KEY
B2_KEY_ID          B2_APPLICATION_KEY
LLM_API_KEY        EMBEDDING_API_KEY  QDRANT_URL               QDRANT_API_KEY
SENTRY_DSN (optional)
```

**Variables**

```
SITE_NAME          WEB_DOMAIN         MCP_DOMAIN
DEFAULT_FROM_EMAIL REPORT_TO
LLM_MODEL          LLM_BASE_URL       EMBEDDING_MODEL
B2_BUCKET_NAME     B2_ENDPOINT
GA_MEASUREMENT_ID (optional)            SUPPORT_EMAIL (optional)
```

`GHCR_PULL_TOKEN` is a classic GitHub token with **only** the `read:packages` scope.

> Variables aren't masked in workflow logs, and a public repository's logs are public. Put anything sensitive in a secret.

In your own copy, also change `IMAGE` and `REGISTRY_USER` at the top of `deploy.yml` to your GitHub user name in lowercase.

## 4. Deploy

Push to `master`, or run **Deploy** from the Actions tab. The first run creates everything, and later runs update it.

Then create an administrator. Run this locally with `DATABASE_URL` set to the production database:

```bash
uv run python manage.py createsuperuser
```

Restart `nexight-mcp` afterwards, or run **Deploy** again. It creates its internal API key at startup and needs a superuser to do so.

## 5. Connect your domains

The pipeline doesn't do this step. Find the values:

```bash
az containerapp env show -n nexight-env -g nexight-rg \
  --query "{ip:properties.staticIp, domain:properties.defaultDomain}"
az containerapp show -n nexight-web -g nexight-rg \
  --query properties.customDomainVerificationId -o tsv
```

Create these DNS records, without a proxy in front, so Azure can issue certificates:

| Type | Name | Value |
|---|---|---|
| A | `example.com` | The IP address |
| CNAME | `mcp` | `nexight-mcp.<domain>` |
| TXT | `asuid` | The verification ID |
| TXT | `asuid.mcp` | The verification ID |

Then connect them. Certificates are free, renew automatically, and can take 20 minutes to issue:

```bash
az containerapp hostname add  -g nexight-rg -n nexight-web --hostname example.com
az containerapp hostname bind -g nexight-rg -n nexight-web --hostname example.com \
  --environment nexight-env --validation-method HTTP

az containerapp hostname add  -g nexight-rg -n nexight-mcp --hostname mcp.example.com
az containerapp hostname bind -g nexight-rg -n nexight-mcp --hostname mcp.example.com \
  --environment nexight-env --validation-method CNAME
```

If you recreate the environment, the IP address, domain and verification ID can all change.

## Part C — Daily report permissions

The job reads metrics with its own managed identity, which needs two read-only roles:

```bash
JOB_MI=$(az containerapp job show -n nexight-daily-report -g nexight-rg \
  --query identity.principalId -o tsv)
RG_ID=$(az group show -n nexight-rg --query id -o tsv)
WS_ID=$(az monitor log-analytics workspace list -g nexight-rg --query "[0].id" -o tsv)

az role assignment create --assignee "$JOB_MI" --role "Monitoring Reader" --scope "$RG_ID"
az role assignment create --assignee "$JOB_MI" --role "Log Analytics Reader" --scope "$WS_ID"
```

Test it with `az containerapp job start -n nexight-daily-report -g nexight-rg`, which sends a real email.

## Operations

| Task | How |
|---|---|
| Change a setting or rotate a key | Update it in GitHub, then run **Deploy** |
| Follow the logs | `az containerapp logs show -n nexight-web -g nexight-rg --follow` |
| Start apps the guard stopped | Run **Deploy**. The guard stops them again if usage is still over 80%. |
| Remove everything | `az group delete -n nexight-rg` |

## Troubleshooting

| Problem | Likely cause |
|---|---|
| "Missing configuration" in the pipeline | A secret or variable isn't set |
| Azure login fails | The federated credential doesn't match the repository or branch |
| "No subscriptions found" | The deploy app has no role on the subscription |
| The image can't be pulled | `GHCR_PULL_TOKEN` has expired or lacks `read:packages` |
| 400 or CSRF errors on your domain | `WEB_DOMAIN` doesn't match the address you opened |
| Everything stopped after a month | The Azure free trial ended. Upgrade to pay-as-you-go. |
| "MCP server not configured" in chat | No superuser existed when the MCP server started |
