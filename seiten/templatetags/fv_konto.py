"""Vorlagen-Helfer für die Kontoseiten."""

from django import template

from seiten.konto import zweite_faktoren as _zweite_faktoren

register = template.Library()


@register.simple_tag
def zweite_faktoren(user):
    """{% zweite_faktoren user as f %} → f.app (bool), f.passkeys (Anzahl)."""
    return _zweite_faktoren(user)
