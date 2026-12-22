import os
import subprocess
import sys
from pathlib import Path

import pytest

# settings.py exige cette variable à l'import; les tests unitaires ne s'y connectent pas
# (les tests d'intégration ont leur conteneur Postgres)
os.environ.setdefault("DATABASE_URL", "postgresql://unused")
os.environ.setdefault("JWT_SECRET", "test-secret")

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session", autouse=True)
def chauff_cmn_schema():
    """Crée vendor/chauff-cmn.yaml (cible des $ref de openapi.yaml), y compris en CI."""
    subprocess.run(
        [str(ROOT / "scripts" / "link-schema.sh")],
        check=True,
        env={**os.environ, "PYTHON": sys.executable},
    )
    return ROOT / "vendor" / "chauff-cmn.yaml"


@pytest.fixture(scope="session", autouse=True)
def prisma_client_generated():
    """Génère le client Prisma (absent d'un venv fraîchement installé, y compris en CI)."""
    subprocess.run([str(Path(sys.executable).parent / "prisma"), "generate"], check=True, cwd=ROOT, env=os.environ)
