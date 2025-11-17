#!/usr/bin/env python3
"""
API & SDK Catalog - GitHub Repository Sync Script

Fetches repositories from GitHub organizations, classifies them as APIs/SDKs,
and stores them in a PostgreSQL database.
"""

import os
import sys
import time
import json
import logging
from typing import List, Dict, Any, Optional
from datetime import datetime

import psycopg2
from psycopg2.extras import execute_values
import requests
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configuration
DATABASE_URL = os.getenv('DATABASE_URL')
GITHUB_TOKEN = os.getenv('GITHUB_TOKEN')
BATCH_SIZE = int(os.getenv('BATCH_SIZE', 5))
RATE_LIMIT_DELAY = int(os.getenv('RATE_LIMIT_DELAY', 3))

# Logging setup
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def get_db_connection():
    """Create and return a database connection."""
    if not DATABASE_URL:
        logger.error("DATABASE_URL not set in environment variables")
        sys.exit(1)

    try:
        conn = psycopg2.connect(DATABASE_URL)
        return conn
    except Exception as e:
        logger.error(f"Failed to connect to database: {e}")
        sys.exit(1)


def fetch_github_repos(org_login: str) -> Optional[List[Dict[str, Any]]]:
    """Fetch repositories for a GitHub organization using GraphQL API."""
    if not GITHUB_TOKEN:
        logger.error("GITHUB_TOKEN not set in environment variables")
        return None

    query = """
    query($org: String!, $cursor: String) {
        organization(login: $org) {
            repositories(first: 100, after: $cursor, orderBy: {field: STARGAZERS, direction: DESC}) {
                pageInfo {
                    hasNextPage
                    endCursor
                }
                nodes {
                    id
                    databaseId
                    name
                    nameWithOwner
                    url
                    homepageUrl
                    description
                    primaryLanguage {
                        name
                    }
                    languages(first: 10) {
                        nodes {
                            name
                        }
                    }
                    repositoryTopics(first: 20) {
                        nodes {
                            topic {
                                name
                            }
                        }
                    }
                    stargazerCount
                    isFork
                    isArchived
                    isTemplate
                    defaultBranchRef {
                        name
                    }
                    createdAt
                    updatedAt
                    pushedAt
                }
            }
        }
    }
    """

    headers = {
        'Authorization': f'Bearer {GITHUB_TOKEN}',
        'Content-Type': 'application/json'
    }

    all_repos = []
    cursor = None

    try:
        while True:
            variables = {
                'org': org_login,
                'cursor': cursor
            }

            response = requests.post(
                'https://api.github.com/graphql',
                json={'query': query, 'variables': variables},
                headers=headers,
                timeout=30
            )
            response.raise_for_status()

            data = response.json()

            if 'errors' in data:
                logger.error(f"GraphQL errors for {org_login}: {data['errors']}")
                return None

            org_data = data.get('data', {}).get('organization')
            if not org_data:
                logger.warning(f"No organization data found for {org_login}")
                return None

            repos = org_data['repositories']['nodes']
            all_repos.extend(repos)

            page_info = org_data['repositories']['pageInfo']
            if not page_info['hasNextPage']:
                break

            cursor = page_info['endCursor']
            logger.info(f"Fetching next page for {org_login} (cursor: {cursor})")

        logger.info(f"Fetched {len(all_repos)} repos for {org_login}")
        return all_repos

    except requests.exceptions.RequestException as e:
        logger.error(f"Failed to fetch repos for {org_login}: {e}")
        return None


def classify_repository(repo: Dict[str, Any]) -> Dict[str, Any]:
    """Classify a repository to determine if it's an API, SDK, or CLI tool."""
    score = 0.0
    signals = []

    name = repo.get('name', '').lower()
    desc = (repo.get('description') or '').lower()
    topics = [t['topic']['name'].lower() for t in repo.get('repositoryTopics', {}).get('nodes', [])]
    primary_lang = repo.get('primaryLanguage', {}).get('name', '') if repo.get('primaryLanguage') else ''

    # Name patterns
    if 'sdk' in name:
        score += 0.3
        signals.append('name:sdk')
    if 'api-client' in name or 'api_client' in name:
        score += 0.25
        signals.append('name:api-client')
    if 'rest-api' in name or 'rest_api' in name or 'restapi' in name:
        score += 0.25
        signals.append('name:rest-api')
    if 'openapi' in name or 'swagger' in name:
        score += 0.2
        signals.append('name:openapi')
    if name.endswith(('-js', '-py', '-java', '-go', '-ruby', '-php', '-swift', '-kotlin')):
        score += 0.15
        signals.append('name:lang-suffix')
    if name.endswith('client'):
        score += 0.15
        signals.append('name:client')
    if name.endswith('cli'):
        score += 0.1
        signals.append('name:cli')

    # Description patterns
    if 'sdk for' in desc:
        score += 0.25
        signals.append('desc:sdk-for')
    if 'api client' in desc:
        score += 0.2
        signals.append('desc:api-client')
    if 'client library' in desc:
        score += 0.2
        signals.append('desc:client-library')
    if 'rest api' in desc:
        score += 0.15
        signals.append('desc:rest-api')
    if 'official' in desc and ('sdk' in desc or 'client' in desc or 'library' in desc):
        score += 0.3
        signals.append('desc:official')

    # Topics
    topic_weights = {
        'sdk': 0.25,
        'api': 0.15,
        'client': 0.15,
        'rest-api': 0.2,
        'openapi': 0.15,
        'api-client': 0.2,
        'cli': 0.1,
        'library': 0.1
    }

    for topic in topics:
        if topic in topic_weights:
            score += topic_weights[topic]
            signals.append(f'topic:{topic}')

    # Language bonus
    sdk_langs = ['Python', 'JavaScript', 'TypeScript', 'Java', 'Go', 'Ruby', 'PHP', 'C#', 'Swift', 'Kotlin', 'Rust', 'C++']
    if primary_lang in sdk_langs:
        score += 0.1
        signals.append(f'lang:{primary_lang}')

    # Penalties
    if repo.get('isFork'):
        score *= 0.5
    if repo.get('isArchived'):
        score *= 0.7
    if repo.get('stargazerCount', 0) < 10:
        score *= 0.8

    final_score = min(score, 1.0)

    return {
        'is_api_or_sdk': final_score >= 0.25,
        'is_sdk': 'sdk' in ' '.join(signals) and final_score >= 0.3,
        'is_server_api': 'api' in ' '.join(signals) and 'client' not in ' '.join(signals) and final_score >= 0.25,
        'is_cli_tool': 'cli' in ' '.join(signals) and final_score >= 0.2,
        'classification_score': round(final_score, 4),
        'classification_signals': signals
    }


def process_and_store_repos(conn, company_id: str, org_login: str, repos: List[Dict[str, Any]]) -> int:
    """Process repositories and store them in the database."""
    if not repos:
        return 0

    processed_repos = []

    for repo in repos:
        languages = [lang['name'] for lang in repo.get('languages', {}).get('nodes', [])]
        topics = [t['topic']['name'] for t in repo.get('repositoryTopics', {}).get('nodes', [])]

        classification = classify_repository(repo)

        processed_repo = (
            repo['databaseId'],
            company_id,
            org_login,
            repo['name'],
            repo['nameWithOwner'],
            repo['url'],
            repo.get('description'),
            repo.get('homepageUrl'),
            repo.get('primaryLanguage', {}).get('name') if repo.get('primaryLanguage') else None,
            json.dumps(languages),
            json.dumps(topics),
            repo.get('stargazerCount', 0),
            repo.get('isFork', False),
            repo.get('isArchived', False),
            repo.get('isTemplate', False),
            repo.get('defaultBranchRef', {}).get('name') if repo.get('defaultBranchRef') else None,
            repo.get('createdAt'),
            repo.get('updatedAt'),
            repo.get('pushedAt'),
            classification['is_api_or_sdk'],
            classification['is_sdk'],
            classification['is_server_api'],
            classification['is_cli_tool'],
            classification['classification_score'],
            json.dumps(classification['classification_signals'])
        )
        processed_repos.append(processed_repo)

    # Bulk upsert repos
    insert_query = """
        INSERT INTO repos (
            github_id, company_id, org_login, name, full_name, html_url,
            description, homepage_url, primary_language, languages, topics,
            stargazers_count, is_fork, is_archived, is_template, default_branch,
            created_at_github, updated_at_github, pushed_at,
            is_api_or_sdk, is_sdk, is_server_api, is_cli_tool,
            classification_score, classification_signals
        ) VALUES %s
        ON CONFLICT (github_id) DO UPDATE SET
            description = EXCLUDED.description,
            stargazers_count = EXCLUDED.stargazers_count,
            languages = EXCLUDED.languages,
            topics = EXCLUDED.topics,
            is_api_or_sdk = EXCLUDED.is_api_or_sdk,
            is_sdk = EXCLUDED.is_sdk,
            is_server_api = EXCLUDED.is_server_api,
            is_cli_tool = EXCLUDED.is_cli_tool,
            classification_score = EXCLUDED.classification_score,
            classification_signals = EXCLUDED.classification_signals,
            last_fetched_at = NOW()
    """

    try:
        with conn.cursor() as cursor:
            execute_values(cursor, insert_query, processed_repos)
            conn.commit()

        logger.info(f"Stored {len(processed_repos)} repos for {org_login}")
        return len(processed_repos)

    except Exception as e:
        conn.rollback()
        logger.error(f"Failed to store repos for {org_login}: {e}")
        return 0


def update_company_sync_time(conn, company_id: str):
    """Update the last_synced_at timestamp for a company."""
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "UPDATE companies SET last_synced_at = NOW() WHERE id = %s",
                (company_id,)
            )
            conn.commit()
    except Exception as e:
        conn.rollback()
        logger.error(f"Failed to update sync time for company {company_id}: {e}")


def sync_companies(limit: Optional[int] = None):
    """Main function to sync repositories for active companies."""
    conn = get_db_connection()

    try:
        # Fetch active companies
        with conn.cursor() as cursor:
            query = """
                SELECT id, github_org_login
                FROM companies
                WHERE is_active = true
                ORDER BY last_synced_at ASC NULLS FIRST
            """
            if limit:
                query += f" LIMIT {limit}"

            cursor.execute(query)
            companies = cursor.fetchall()

        logger.info(f"Starting sync for {len(companies)} companies")

        total_repos = 0
        api_sdk_count = 0

        for idx, (company_id, org_login) in enumerate(companies, 1):
            logger.info(f"[{idx}/{len(companies)}] Processing {org_login}...")

            # Fetch repos from GitHub
            repos = fetch_github_repos(org_login)

            if repos is None:
                logger.warning(f"Skipping {org_login} due to errors")
                continue

            # Process and store repos
            stored_count = process_and_store_repos(conn, company_id, org_login, repos)
            total_repos += stored_count

            # Count API/SDK repos
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT COUNT(*) FROM repos WHERE company_id = %s AND is_api_or_sdk = true",
                    (company_id,)
                )
                company_api_sdk_count = cursor.fetchone()[0]
                api_sdk_count += company_api_sdk_count

            # Update company sync time
            update_company_sync_time(conn, company_id)

            logger.info(f"✓ {org_login}: {stored_count} repos ({company_api_sdk_count} API/SDK)")

            # Rate limiting
            if idx < len(companies):
                time.sleep(RATE_LIMIT_DELAY)

        logger.info(f"\n{'='*60}")
        logger.info(f"Sync complete!")
        logger.info(f"Companies processed: {len(companies)}")
        logger.info(f"Total repos synced: {total_repos}")
        logger.info(f"API/SDK repos found: {api_sdk_count}")
        logger.info(f"{'='*60}")

    finally:
        conn.close()


if __name__ == '__main__':
    # Parse command line arguments
    limit = BATCH_SIZE
    if len(sys.argv) > 1:
        try:
            limit = int(sys.argv[1])
        except ValueError:
            logger.error(f"Invalid limit: {sys.argv[1]}")
            sys.exit(1)

    logger.info(f"Starting sync with limit: {limit}")
    sync_companies(limit=limit)
