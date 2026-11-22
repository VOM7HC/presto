"""Helpers that keep Python 2 comparison semantics working on Python 3."""


def cmp(a, b):
    """Python 2 style three-way comparison."""
    return (a > b) - (a < b)


def py2_ordering(cls):
    """Class decorator: derive rich comparisons from a __cmp__ method."""
    cls.__lt__ = lambda self, other: self.__cmp__(other) < 0
    cls.__le__ = lambda self, other: self.__cmp__(other) <= 0
    cls.__gt__ = lambda self, other: self.__cmp__(other) > 0
    cls.__ge__ = lambda self, other: self.__cmp__(other) >= 0
    cls.__eq__ = lambda self, other: self.__cmp__(other) == 0
    cls.__ne__ = lambda self, other: self.__cmp__(other) != 0
    if '__hash__' not in cls.__dict__:
        cls.__hash__ = object.__hash__
    return cls
