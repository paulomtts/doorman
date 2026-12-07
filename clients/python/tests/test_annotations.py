"""Every public method's annotations can be read, on Python 3.14 and later too, where they are read lazily in the class's
namespace: a method named `list` must not hide the built-in `list` from the annotations beside it."""

import inspect
import typing

import pytest

from doorman_client import Credits, Deliveries, Events, Jobs, Members


@pytest.mark.parametrize("kind", [Credits, Deliveries, Events, Jobs, Members])
def test_every_method_s_annotations_can_be_read(kind):
    for name, method in inspect.getmembers(kind, inspect.isfunction):
        if not name.startswith("_"):
            typing.get_type_hints(method)
