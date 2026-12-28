import logging

from django.core.cache.backends.redis import RedisCache
from redis.exceptions import RedisError

log = logging.getLogger(__name__)


class SpareRedisCache(RedisCache):
    """Redis saves work, it is not needed for an answer. So without it, nothing is found or kept."""

    def get(self, key, default=None, version=None):
        try:
            return super().get(key, default, version)
        except RedisError as error:
            log.warning("Redis cannot be read: %s", error)
            return default

    def set(self, *args, **options):
        try:
            super().set(*args, **options)
        except RedisError as error:
            log.warning("Redis cannot be written: %s", error)
