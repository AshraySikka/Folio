import secrets

from allauth.account.adapter import DefaultAccountAdapter
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django.conf import settings
from django.core.exceptions import ValidationError

NOT_INVITED = "This address is not on the invite list."


def may_sign_up(email: str) -> bool:
    return settings.SIGNUP_OPEN or (email or "").strip().lower() in settings.ALLOWED_EMAILS


def six_digits() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


class AccountAdapter(DefaultAccountAdapter):
    def generate_email_verification_code(self) -> str:
        return six_digits()

    def generate_password_reset_code(self) -> str:
        return six_digits()

    def clean_email(self, email):
        email = super().clean_email(email).lower()
        if not may_sign_up(email):
            raise ValidationError(NOT_INVITED)
        return email


class SocialAccountAdapter(DefaultSocialAccountAdapter):
    def is_open_for_signup(self, request, sociallogin):
        return may_sign_up(sociallogin.user.email)
