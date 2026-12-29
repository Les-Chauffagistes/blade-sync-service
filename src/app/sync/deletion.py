from chauff_cmn.deletion import DeletionConsumer

from app.sync.store import SyncStore
from settings import settings


def build_deletion_consumer(store: SyncStore) -> DeletionConsumer | None:
    """None tant que le service n'est pas configuré pour suivre les suppressions de compte."""
    if not settings.auth_service_url or not settings.deletion_token:
        return None
    return DeletionConsumer(settings.auth_service_url, settings.deletion_token, store.delete)
