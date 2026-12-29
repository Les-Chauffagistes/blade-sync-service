#!/bin/sh
# Entrypoint commun aux services Python : lit les secrets Swarm (/run/secrets), construit
# les variables d'environnement dérivées, applique les migrations Prisma, puis remplace le shell
# par la commande (CMD) pour que l'application soit PID 1 et reçoive le SIGTERM de `docker stop`.
set -eu

# Python pour l'encodage : un mot de passe peut contenir @, :, / ou %
DB_PASSWORD=$(cat /run/secrets/db_password)
export DB_PASSWORD
DATABASE_URL=$(python -c '
import os
from urllib.parse import quote

q = lambda value: quote(value, safe="")
user, password, host, name = (os.environ[k] for k in ("DB_USER", "DB_PASSWORD", "DB_HOST", "DB_NAME"))
print(f"postgresql://{q(user)}:{q(password)}@{host}:5432/{q(name)}")
')
export DATABASE_URL
unset DB_PASSWORD

JWT_SECRET=$(cat /run/secrets/jwt_secret)
export JWT_SECRET
if [ -f /run/secrets/deletion_token ]; then
  DELETION_TOKEN=$(cat /run/secrets/deletion_token)
  export DELETION_TOKEN
fi
# Autres secrets du service : API_KEY=$(cat /run/secrets/api_key); export API_KEY

# Prisma pose lui-même un verrou consultatif : plusieurs réplicas qui démarrent ensemble s'attendent.
until prisma migrate deploy; do
  echo "DB pas prête, nouvel essai dans 2s..."
  sleep 2
done

exec "$@"
