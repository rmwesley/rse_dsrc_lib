"""Campaign: the cases of tools/check_campaign.py (fake runner, no beacon)."""
import asyncio
import logging

import pytest

from rse_dsrc_lib.tools import check_campaign


@pytest.mark.parametrize("case", check_campaign.CASES, ids=lambda case: case.__name__)
def test_campaign(case):
    logging.disable(logging.CRITICAL)       # the campaign logs the unknown TD forced by a case
    try:
        assert asyncio.run(case())
    finally:
        logging.disable(logging.NOTSET)
