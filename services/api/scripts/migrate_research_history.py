from __future__ import annotations

import argparse
from dataclasses import replace
import json
import re

from quantagent.research.database import MySqlSettings, ResearchRepository
from quantagent.research.migrations import apply_migrations, migration_checksum


def main() -> None:
    parser = argparse.ArgumentParser(description="Explicit additive research history migration. Does not create or delete databases.")
    parser.add_argument("--database", required=True)
    parser.add_argument("--confirm-database", required=True)
    parser.add_argument("--expected-checksum", required=True)
    args = parser.parse_args()
    if args.database != args.confirm_database or not re.fullmatch(r"[A-Za-z0-9_]{1,64}", args.database):
        parser.error("数据库确认不匹配")
    if args.expected_checksum != migration_checksum():
        parser.error("迁移脚本校验和与经过验证的版本不符")
    settings = replace(MySqlSettings.from_env(), database=args.database)
    print(json.dumps({"database": settings.database, "migrations": apply_migrations(ResearchRepository(settings))}, ensure_ascii=True))


if __name__ == "__main__":
    main()
