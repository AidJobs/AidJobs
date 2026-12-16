#!/usr/bin/env python3
"""
DEPRECATED — use: python scripts/migrate.py check
(docs/runbooks/schema-migrations.md).

Check if enrichment tables have been migrated to the AidJobs database.
"""
import os
import sys
import warnings
from urllib.parse import urlparse

warnings.warn(
    "check_migration_status.py is deprecated; use scripts/migrate.py check",
    DeprecationWarning,
    stacklevel=1,
)

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:
    print("Error: psycopg2 not installed. Run: pip install psycopg2-binary")
    sys.exit(1)


def check_tables_exist(cursor):
    """Check if enrichment tables exist."""
    enrichment_tables = [
        'enrichment_reviews',
        'enrichment_history',
        'enrichment_feedback',
        'enrichment_ground_truth'
    ]
    
    cursor.execute("""
        SELECT table_name 
        FROM information_schema.tables 
        WHERE table_schema = 'public' 
        AND table_name = ANY(%s)
        ORDER BY table_name
    """, (enrichment_tables,))
    
    existing = [row[0] for row in cursor.fetchall()]
    missing = set(enrichment_tables) - set(existing)
    
    return existing, missing


def main():
    # Check for AIDJOBS_DB_URL
    db_url = os.getenv("AIDJOBS_DB_URL")
    
    if not db_url:
        print("Error: AIDJOBS_DB_URL environment variable is not set")
        print()
        print("The database is on AWS Lightsail and is private. Set AIDJOBS_DB_URL to its")
        print("PostgreSQL URL, or run this on the Lightsail server (where it is already set)")
        print("or through an SSH tunnel.")
        print()
        print("Then set it as an environment variable:")
        print("  export AIDJOBS_DB_URL='postgresql://...'")
        sys.exit(1)
    
    # Parse and clean URL
    cleaned_url = db_url.replace('[', '').replace(']', '')
    parsed = urlparse(cleaned_url)
    
    print("Checking Migration Status")
    print("=" * 60)
    print(f"Connecting to: {parsed.hostname}:{parsed.port}")
    print()
    
    # Connect to database
    try:
        conn = psycopg2.connect(cleaned_url, connect_timeout=5)
        cursor = conn.cursor(cursor_factory=RealDictCursor)
    except Exception as e:
        print(f"✗ Error connecting to database: {e}")
        sys.exit(1)
    
    try:
        # Check if tables exist
        existing, missing = check_tables_exist(cursor)
        
        print("Enrichment Tables Status:")
        print("-" * 60)
        
        for table in ['enrichment_reviews', 'enrichment_history', 
                     'enrichment_feedback', 'enrichment_ground_truth']:
            if table in existing:
                # Get row count
                cursor.execute(f"SELECT COUNT(*) as count FROM {table}")
                count = cursor.fetchone()['count']
                print(f"  ✓ {table:30} EXISTS ({count} rows)")
            else:
                print(f"  ✗ {table:30} MISSING")
        
        print()
        
        if missing:
            print("⚠ Migration Required!")
            print()
            print("To apply the migration, run:")
            print("  python apps/backend/scripts/apply_sql.py")
            print()
            print("Or manually apply the SQL from infra/schema_baseline.sql")
            print("(The script is idempotent - safe to run multiple times)")
            sys.exit(1)
        else:
            print("✓ All enrichment tables exist - migration complete!")
            sys.exit(0)
            
    except Exception as e:
        print(f"✗ Error checking tables: {e}")
        sys.exit(1)
    finally:
        cursor.close()
        conn.close()


if __name__ == "__main__":
    main()

