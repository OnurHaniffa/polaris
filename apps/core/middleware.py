from django.conf import settings
from django.middleware.locale import LocaleMiddleware
from django.utils import translation
from django.utils.functional import SimpleLazyObject

from apps.accounts.permissions import ordered_roles

from .programs import active_program

SESSION_KEY = "active_role"


class ActiveRoleMiddleware:
    """Sets request.active_role and request.available_roles (spec §4.8).
    The active role picks the home page and navbar only; access is decided by memberships."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.active_role = None
        request.available_roles = []
        if request.user.is_authenticated:
            roles = ordered_roles(request.user)
            chosen = request.session.get(SESSION_KEY)
            if chosen not in roles:
                chosen = roles[0] if roles else None
                if chosen:
                    request.session[SESSION_KEY] = chosen
                else:
                    request.session.pop(SESSION_KEY, None)
            request.active_role = chosen
            request.available_roles = roles
        request.active_program = SimpleLazyObject(lambda: active_program(request))
        return self.get_response(request)


class ChosenLanguageMiddleware(LocaleMiddleware):
    """English unless the user picked a language in the switcher.

    Django's LocaleMiddleware also follows the browser's Accept-Language header. Only a few
    pages are translated so far, so a Turkish browser would get a mix of both languages.
    Here the cookie set by the language switcher is the only thing that turns Turkish on.
    """

    def process_request(self, request):
        chosen = request.COOKIES.get(settings.LANGUAGE_COOKIE_NAME)
        try:
            language = translation.get_supported_language_variant(chosen or settings.LANGUAGE_CODE)
        except LookupError:
            language = translation.get_supported_language_variant(settings.LANGUAGE_CODE)
        translation.activate(language)
        request.LANGUAGE_CODE = translation.get_language()
