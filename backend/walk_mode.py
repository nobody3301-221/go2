"""Operator-confirmed mode mapping. No mode number is assumed by the app."""
import os


def confirmed_walk_mode():
    value = os.getenv('GO2_CONFIRMED_FREE_WALK_MODE', '')
    if not value.isdecimal() or len(value) > 5:
        return None
    mode = int(value)
    # 1002 was also observed when walking failed. It needs a separate,
    # deliberate administrator confirmation in addition to the mode setting.
    if (confirmed_walk_field() == 'error_code' and mode == 1002
            and os.getenv('GO2_ADMIN_CONFIRMED_WALK_ERROR_CODE_1002') != '1'):
        return None
    return mode if 0 <= mode <= 65535 else None


def confirmed_walk_field():
    value = os.getenv('GO2_CONFIRMED_FREE_WALK_FIELD', 'error_code')
    return value if value in ('mode', 'error_code') else None
