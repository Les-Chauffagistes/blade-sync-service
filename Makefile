.PHONY: schema install test clean generate lock db

install:
	uv venv --allow-existing
	uv pip install -r requirements.txt -r requirements-dev.txt
	$(MAKE) schema
	# Échoue tant que schema.prisma n'a aucun modèle (normal pour un service tout neuf)
	-DATABASE_URL=postgresql://unused uv run prisma generate

# Lien vers le schema OpenAPI de chauff-cmn, requis par les $ref de openapi.yaml
schema:
	./scripts/link-schema.sh

test: schema
	uv run pytest

clean:
	rm -rf vendor

generate: schema
	./scripts/generate.sh

# Recompile requirements.txt (avec hashes) depuis requirements.in. Nécessite l'index privé (PIP_EXTRA_INDEX_URL, VPN).
lock:
	uv tool run --python 3.13 --from pip-tools pip-compile --allow-unsafe --generate-hashes --no-emit-index-url \
		--output-file=requirements.txt --trusted-host=172.16.0.1 requirements.in

# Postgres local + migrations Prisma (DATABASE_URL : cf. .env.example)
db:
	docker compose up -d --wait db
	uv run prisma migrate deploy
