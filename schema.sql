-- API & SDK Catalog Database Schema

-- Companies table (GitHub organizations)
CREATE TABLE IF NOT EXISTS companies (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    github_org_login VARCHAR(255) UNIQUE NOT NULL,
    github_url TEXT NOT NULL,
    is_active BOOLEAN DEFAULT true,
    clay_id VARCHAR(255),
    last_synced_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_companies_org_login ON companies(github_org_login);
CREATE INDEX idx_companies_active ON companies(is_active);
CREATE INDEX idx_companies_last_synced ON companies(last_synced_at);

-- Repositories table
CREATE TABLE IF NOT EXISTS repos (
    id SERIAL PRIMARY KEY,
    github_id BIGINT UNIQUE NOT NULL,
    company_id UUID REFERENCES companies(id) ON DELETE CASCADE,
    org_login VARCHAR(255) NOT NULL,
    name VARCHAR(255) NOT NULL,
    full_name VARCHAR(510) NOT NULL,
    html_url TEXT NOT NULL,
    description TEXT,
    homepage_url TEXT,
    primary_language VARCHAR(100),
    languages JSONB DEFAULT '[]'::jsonb,
    topics JSONB DEFAULT '[]'::jsonb,
    stargazers_count INTEGER DEFAULT 0,
    is_fork BOOLEAN DEFAULT false,
    is_archived BOOLEAN DEFAULT false,
    is_template BOOLEAN DEFAULT false,
    default_branch VARCHAR(255),
    created_at_github TIMESTAMP,
    updated_at_github TIMESTAMP,
    pushed_at TIMESTAMP,

    -- Classification fields
    is_api_or_sdk BOOLEAN DEFAULT false,
    is_sdk BOOLEAN DEFAULT false,
    is_server_api BOOLEAN DEFAULT false,
    is_cli_tool BOOLEAN DEFAULT false,
    classification_score DECIMAL(5,4) DEFAULT 0,
    classification_signals JSONB DEFAULT '[]'::jsonb,

    -- Metadata
    last_fetched_at TIMESTAMP DEFAULT NOW(),
    created_at TIMESTAMP DEFAULT NOW(),

    UNIQUE(company_id, name)
);

CREATE INDEX idx_repos_github_id ON repos(github_id);
CREATE INDEX idx_repos_company_id ON repos(company_id);
CREATE INDEX idx_repos_org_login ON repos(org_login);
CREATE INDEX idx_repos_classification ON repos(is_api_or_sdk, is_sdk, is_server_api);
CREATE INDEX idx_repos_stargazers ON repos(stargazers_count DESC);

-- Helper view for API/SDK repos only
CREATE OR REPLACE VIEW api_sdk_repos AS
SELECT
    r.*,
    c.github_org_login as company_name
FROM repos r
JOIN companies c ON r.company_id = c.id
WHERE r.is_api_or_sdk = true
ORDER BY r.classification_score DESC, r.stargazers_count DESC;
