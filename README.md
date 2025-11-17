# API & SDK Catalog

Automated system to discover, classify, and catalog APIs, SDKs, and developer tools from GitHub organizations.

## Overview

This tool:
- Fetches repositories from GitHub organizations
- Classifies repos as APIs, SDKs, CLI tools based on heuristics
- Stores structured data in PostgreSQL for analysis
- Designed for sales intelligence and developer relations

## Quick Start

### 1. Prerequisites

- Python 3.8+
- PostgreSQL database
- GitHub Personal Access Token

### 2. Database Setup

**Option A: Railway (Recommended)**
```bash
# Install Railway CLI
brew install railway

# Create new project and provision Postgres
railway init
railway add postgresql
railway variables  # Copy DATABASE_URL
```

**Option B: Local PostgreSQL**
```bash
createdb api_sdk_catalog
```

**Option C: Cloud Providers**
- [Supabase](https://supabase.com) - Free tier available
- [Neon](https://neon.tech) - Serverless Postgres
- [Railway](https://railway.app) - Integrated platform

### 3. Create Database Schema

```bash
psql $DATABASE_URL -f schema.sql
```

### 4. Populate Companies Table

You need to add GitHub organizations to sync. You can either:

**From CSV:**
```sql
COPY companies (github_url, github_org_login, is_active)
FROM '/path/to/your/companies.csv'
WITH (FORMAT csv, HEADER true);
```

**Or manually:**
```sql
INSERT INTO companies (github_org_login, github_url, is_active)
VALUES
    ('stripe', 'https://github.com/stripe', true),
    ('vercel', 'https://github.com/vercel', true),
    ('openai', 'https://github.com/openai', true);
```

### 5. Install Dependencies

```bash
pip install -r requirements.txt
```

### 6. Configure Environment

```bash
cp .env.example .env
# Edit .env with your credentials
```

Required variables:
- `DATABASE_URL` - PostgreSQL connection string
- `GITHUB_TOKEN` - GitHub Personal Access Token ([create one](https://github.com/settings/tokens))
- `BATCH_SIZE` - Number of companies to process per run (default: 5)
- `RATE_LIMIT_DELAY` - Seconds between API calls (default: 3)

### 7. Run Sync

```bash
# Sync 5 companies (default)
python sync_repos.py

# Sync specific number
python sync_repos.py 10

# Sync all active companies
python sync_repos.py 999999
```

## Usage

The script will:
1. Query active companies from the database
2. Fetch repos from GitHub GraphQL API (handles pagination)
3. Classify each repo based on name, description, topics, language
4. Bulk insert/update repos in the database
5. Update company sync timestamps
6. Respect rate limits with delays

### Classification Logic

Repos are scored on multiple signals:
- **Name patterns**: sdk, api-client, rest-api, cli, etc.
- **Description keywords**: "SDK for", "API client", "official", etc.
- **Topics**: sdk, api, client, openapi, etc.
- **Language**: Common SDK languages (Python, JS, Go, etc.)
- **Penalties**: Forks, archived repos, low stars

Thresholds:
- `is_api_or_sdk`: score ≥ 0.25
- `is_sdk`: contains SDK signals and score ≥ 0.3
- `is_server_api`: contains API signals (non-client) and score ≥ 0.25
- `is_cli_tool`: contains CLI signals and score ≥ 0.2

### Query Examples

```sql
-- View all API/SDK repos
SELECT * FROM api_sdk_repos;

-- Top SDKs by stars
SELECT company_name, name, stargazers_count, classification_score
FROM api_sdk_repos
WHERE is_sdk = true
ORDER BY stargazers_count DESC
LIMIT 20;

-- Companies with most SDKs
SELECT
    c.github_org_login,
    COUNT(*) FILTER (WHERE r.is_sdk = true) as sdk_count,
    COUNT(*) as total_repos
FROM companies c
JOIN repos r ON r.company_id = c.id
GROUP BY c.id
ORDER BY sdk_count DESC;

-- Classification signal analysis
SELECT
    signal,
    COUNT(*) as count
FROM repos,
    jsonb_array_elements_text(classification_signals) as signal
WHERE is_api_or_sdk = true
GROUP BY signal
ORDER BY count DESC;
```

## Deployment

### Railway

1. Create `railway.toml`:
```toml
[build]
builder = "nixpacks"

[deploy]
startCommand = "python sync_repos.py"
```

2. Deploy:
```bash
railway up
```

3. Set up scheduled runs in Railway dashboard or use cron syntax

### Local Scheduling

**macOS/Linux (cron):**
```bash
# Edit crontab
crontab -e

# Add daily run at 2am
0 2 * * * cd /path/to/api-sdk-catalog && /path/to/python sync_repos.py >> sync.log 2>&1
```

**Windows (Task Scheduler):**
Create a scheduled task to run `python sync_repos.py` daily

## Project Structure

```
api-sdk-catalog/
├── sync_repos.py       # Main script
├── schema.sql          # Database schema
├── requirements.txt    # Python dependencies
├── .env               # Environment variables (not in git)
├── .env.example       # Environment template
├── .gitignore         # Git ignore rules
└── README.md          # This file
```

## Troubleshooting

**"Authentication failed" error:**
- Check your `GITHUB_TOKEN` is valid
- Ensure token has `read:org` and `repo` scopes

**"Could not resolve to an Organization" error:**
- Some entries in your companies table may be repo URLs instead of org URLs
- Clean up with: `DELETE FROM companies WHERE github_org_login LIKE '%/%'`

**Database connection errors:**
- Verify `DATABASE_URL` format: `postgresql://user:pass@host:5432/dbname`
- Check database is accessible from your network

**Rate limiting:**
- Increase `RATE_LIMIT_DELAY` in .env
- Reduce `BATCH_SIZE` for slower syncs

## License

MIT
