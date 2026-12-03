# -*- coding: utf-8 -*-
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "pkg"))

FIX = os.path.join(HERE, "data", "fixtures.json")


@pytest.fixture(scope="session")
def fx():
    with open(FIX, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="session")
def schemas(fx):
    return fx["schemas"]


@pytest.fixture(scope="session")
def fixtures(fx):
    return fx["fixtures"]


@pytest.fixture(scope="session")
def v():
    from validator import StructuredOutputValidator
    return StructuredOutputValidator()


@pytest.fixture(scope="session")
def vl():
    from validator import StructuredOutputValidator
    return StructuredOutputValidator("lite")


def by_id(fixtures, fid):
    for f in fixtures:
        if f["id"] == fid:
            return f
    raise KeyError(fid)
