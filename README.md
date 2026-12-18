# service-template (variante Prisma)

Template de microservice Python : FastAPI + Prisma (Postgres), routes et modèles générés depuis `openapi.yaml`.

## Créer un service

1. Créer le dépôt depuis ce template.
2. Remplacer le placeholder `service-template` (`grep -rn service-template .`) :
   `SERVICE_NAME` et `FastAPI(title=...)` dans `src/app/main.py`, `info` dans `openapi.yaml`,
   `service-name` dans `.github/workflows/build.yml`, `sonar-project.properties`.
3. Écrire le schéma du service dans `prisma/schema.prisma`, puis créer la migration initiale
   (`make db` puis `uv run prisma migrate dev --name init`). Tant qu'il n'y a aucun modèle, Prisma refuse
   de générer le client : `make install` signale l'erreur et le build de l'image Docker échoue à `prisma generate`.
4. Déclarer les secrets du service dans `docker-entrypoint.sh` et `src/settings.py`.

Le package s'appelle toujours `app` : rien à renommer dans `generate.sh`, `.openapi-generator-ignore`,
le Dockerfile ou la CI.

## Développement

```
make install      # venv, dépendances, vendor/chauff-cmn.yaml, client Prisma (VPN : index privé)
make db           # Postgres 16 local seul (docker compose) + migrations
cp .env.example .env
PYTHONPATH=src uv run uvicorn app.main:app --reload
docker compose up --build   # ou l'app complète en Docker (même image, entrypoint et migrations qu'en prod) sur :8000
make test         # les tests d'intégration lancent un Postgres via Docker
make generate     # régénère src/app/apis et src/app/models depuis openapi.yaml
make lock         # recompile requirements.txt (avec hashes) depuis requirements.in
```

Plusieurs services peuvent tourner en local : les ports de l'hôte se changent avec `APP_PORT` et `DB_PORT`
(`DB_PORT=5439 APP_PORT=8001 docker compose up --build`). Le mot de passe de dev est dans `dev/db_password`.

## Conventions

- `openapi.yaml` est la source de vérité. `src/app/apis` et `src/app/models` sont générés, ne pas les modifier.
- Le code écrit à la main est dans `src/app/impl/` (une classe par tag, qui hérite de `Base<Tag>Api`),
  `main.py`, `container.py` et `exceptions.py` (ignorés par le générateur).
- Les services (client Prisma, clients externes) sont construits dans le `lifespan` de `main.py`
  et exposés via `get_container()`.
- Les secrets viennent de `/run/secrets` (Swarm) via `docker-entrypoint.sh`, qui applique aussi
  `prisma migrate deploy` avant de lancer l'application.
