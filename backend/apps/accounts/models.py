from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError("Email is required.")
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra):
        return self.create_user(email, password, is_staff=True, is_superuser=True, **extra)


class User(AbstractUser):
    username = None
    email = models.EmailField(unique=True)
    # Reader preferences are owned by the frontend and stored as one document.
    preferences = models.JSONField(default=dict, blank=True)
    # None means the reader has not been asked yet.
    ask_enabled = models.BooleanField(null=True, default=None)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []
    objects = UserManager()
