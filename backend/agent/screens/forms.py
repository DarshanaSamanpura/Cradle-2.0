"""Fillable forms — what a project declares, so the Screen Assistant knows which tools a
form needs and who may have them.

DERIVED FROM CRADLE-DECISIONS.md #101 (screen awareness D3, decided with the developer
on 2026-10-19). A form is declared in project code, in a module of ``agent/screens/``
that is not Cradle's — found by folder like a toolkit (#67)::

    from agent.screens.forms import Form, register_form

    register_form(Form(
        id="estimate_price", title="Price an estimate line",
        tools=("list_labour", "list_stock"), fields=("labour_hours", "part", "price"),
        never_teach=("price",), opens_with="estimate:update"))

* ``tools`` name project tools; each must be backed by a **read** capability, and a
  form's tools must show only what the people who open the form may see.
* ``opens_with`` is the capability a person needs to be on the form. A turn naming the
  form, from a person who does not hold it, is help only — the screen's word is never
  enough.
* ``fields`` are the ones the assistant may fill; ``never_teach`` the ones a person's
  change to is kept but never taught (an amount).

Startup checks every declaration (``load``) and stops on a wrong one. The Screen
Assistant holds exactly the capabilities behind the declared forms' tools
(``read_capabilities``, CRADLE-DECISIONS.md #104) — never more, and only ever for the
person asking, intersected with what they may see. A turn on the form is offered
those of the form's tools both may use, its memory and ``fill_form``, and nothing else.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

_FORMS: dict[str, Form] = {}


class FormError(RuntimeError):
    """A form declaration Cradle refuses — startup stops on it."""


@dataclass(frozen=True)
class Form:
    """One fillable form, as its project declares it."""

    id: str
    title: str
    tools: tuple[str, ...]
    fields: tuple[str, ...]
    opens_with: str
    never_teach: tuple[str, ...] = field(default=())


def register_form(form: Form) -> None:
    """Declare a form; a second form with the same id is refused."""
    if form.id in _FORMS:
        raise FormError(f"form {form.id!r} is declared twice")
    _FORMS[form.id] = form


def get(form_id: str) -> Form | None:
    """The declared form with this id, or None."""
    return _FORMS.get(form_id)


def declared() -> list[Form]:
    return list(_FORMS.values())


def all_tools() -> list[Any]:
    """Cradle's platform tools and the project's."""
    from agent import tools as project
    from agent.toolkits.adapter import PLATFORM_TOOLS

    return [*PLATFORM_TOOLS, *project.TOOLS]


def tool_capabilities(form: Form, tools: Iterable[Any] | None = None,
                      ) -> dict[str, str | None]:
    """Each of the form's tools -> the capability behind it (None when no such tool)."""
    from agent.authz.capabilities import capability_of

    by_name = {t.name: t for t in (all_tools() if tools is None else tools)}
    found: dict[str, str | None] = {}
    for name in form.tools:
        spec = capability_of(by_name[name].handler) if name in by_name else None
        found[name] = spec.key if spec is not None else None
    return found


def read_capabilities() -> frozenset[str]:
    """Every capability behind a declared form's tools — what the Screen Assistant
    holds (CRADLE-DECISIONS.md #104); ``load`` has refused any that writes."""
    return frozenset(key for form in _FORMS.values()
                     for key in tool_capabilities(form).values() if key is not None)


def problems(form: Form, tools: Iterable[Any] | None = None) -> list[str]:
    """What is wrong with a declaration — empty when it may be used."""
    from agent.authz import declarations

    known = declarations()
    found = [f"form {form.id!r}: tool {name!r} is not a declared project tool"
             for name, key in tool_capabilities(form, tools).items() if key is None]
    found += [f"form {form.id!r}: tool {name!r} needs {key}, which is {known[key].risk}; "
              "a form's tools only read"
              for name, key in tool_capabilities(form, tools).items()
              if key is not None and known[key].risk != "read"]
    if form.opens_with not in known:
        found.append(f"form {form.id!r}: opens_with {form.opens_with!r} is not a declared "
                     "capability")
    found += [f"form {form.id!r}: never_teach {name!r} is not one of its fields"
              for name in form.never_teach if name not in form.fields]
    return found


def load() -> list[Form]:
    """At startup: import the project's form modules and check every declaration;
    a wrong one stops startup, naming what is wrong."""
    from agent.discovery import import_project_forms

    import_project_forms()
    found = [p for form in _FORMS.values() for p in problems(form)]
    if found:
        raise FormError("fillable forms (CRADLE-DECISIONS.md #101): " + "; ".join(found))
    return declared()
