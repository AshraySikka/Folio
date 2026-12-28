from allauth.account.adapter import DefaultAccountAdapter
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django.conf import settings
from django.core.exceptions import ValidationError

NOT_INVITED = "This address is not on the invite list."


def may_sign_up(email: str) -> bool:
    return settings.SIGNUP_OPEN or (email or "").strip().lower() in settings.ALLOWED_EMAILS


class AccountAdapter(DefaultAccountAdapter):
    def clean_email(self, email):
        email = super().clean_email(email).lower()
        if not may_sign_up(email):
            raise ValidationError(NOT_INVITED)
        return email


class SocialAccountAdapter(DefaultSocialAccountAdapter):
    def is_open_for_signup(self, request, sociallogin):
        return may_sign_up(sociallogin.user.email)
