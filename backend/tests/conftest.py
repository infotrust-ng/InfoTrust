import os

os.environ.setdefault("ENABLE_DEV_AUTH", "true")
os.environ.setdefault("JWT_DEV_SECRET", "test-only-secret-do-not-use-in-production")
os.environ.setdefault("APP_ENV", "test")
