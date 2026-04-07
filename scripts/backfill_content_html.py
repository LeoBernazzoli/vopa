"""Backfill content_html for existing modules that only have content_md.

One-shot script to populate the content_html column for MaterialModule
and ModuleVersion rows that were created before the MD→HTML migration.

Usage:
    python scripts/backfill_content_html.py
"""

import asyncio
import sys
from pathlib import Path

# Add project root to path so backend imports work
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select, func

from backend.database import async_session_factory
from backend.models.material import MaterialModule, ModuleVersion
from backend.services.assembler import _md_to_html


async def backfill() -> None:
    async with async_session_factory() as session:
        # Backfill MaterialModule
        stmt = select(MaterialModule).where(
            MaterialModule.content_md.isnot(None),
            MaterialModule.content_html.is_(None),
        )
        result = await session.execute(stmt)
        modules = result.scalars().all()
        print(f"Found {len(modules)} MaterialModule rows to backfill")

        for mod in modules:
            mod.content_html = _md_to_html(mod.content_md or "")

        # Backfill ModuleVersion
        stmt_v = select(ModuleVersion).where(
            ModuleVersion.content_md.isnot(None),
            ModuleVersion.content_html.is_(None),
        )
        result_v = await session.execute(stmt_v)
        versions = result_v.scalars().all()
        print(f"Found {len(versions)} ModuleVersion rows to backfill")

        for ver in versions:
            ver.content_html = _md_to_html(ver.content_md or "")

        await session.commit()
        print(f"Done. Backfilled {len(modules)} modules + {len(versions)} versions.")


if __name__ == "__main__":
    asyncio.run(backfill())
