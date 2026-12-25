"""Deterministic canonical unit normalization for Business IR v2 fields."""
from decimal import Decimal
import re

from semantic_checks import numeric_value

# Canonical time unit is '小时' for all catalog fields whose metadata specifies '小时'.
TIME_TO_HOURS = {
    '小时': Decimal(1),
    '时': Decimal(1),
    'h': Decimal(1),
    'hr': Decimal(1),
    'hrs': Decimal(1),
    'hour': Decimal(1),
    'hours': Decimal(1),
    '分钟': Decimal(1) / Decimal(60),
    '分': Decimal(1) / Decimal(60),
    'min': Decimal(1) / Decimal(60),
    'mins': Decimal(1) / Decimal(60),
    'minute': Decimal(1) / Decimal(60),
    'minutes': Decimal(1) / Decimal(60),
    '秒': Decimal(1) / Decimal(3600),
    's': Decimal(1) / Decimal(3600),
    'sec': Decimal(1) / Decimal(3600),
    'secs': Decimal(1) / Decimal(3600),
    'second': Decimal(1) / Decimal(3600),
    'seconds': Decimal(1) / Decimal(3600),
    '天': Decimal(24),
    '日': Decimal(24),
    'd': Decimal(24),
    'day': Decimal(24),
    'days': Decimal(24),
}

UNIT_ALIASES = {
    '时': '小时', 'h': '小时', 'hr': '小时', 'hrs': '小时', 'hour': '小时', 'hours': '小时',
    '分': '分钟', 'min': '分钟', 'mins': '分钟', 'minute': '分钟', 'minutes': '分钟',
    's': '秒', 'sec': '秒', 'secs': '秒', 'second': '秒', 'seconds': '秒',
    '日': '天', 'd': '天', 'day': '天', 'days': '天',
    'fh': '飞行小时', 'flight_hour': '飞行小时', 'flight_hours': '飞行小时',
    'ch': '日历小时', 'calendar_hour': '日历小时', 'calendar_hours': '日历小时',
    'fc': '起降循环', 'flight_cycle': '起降循环', 'flight_cycles': '起降循环',
}

RATE_UNIT_RE = re.compile(
    r'^\s*(?:次)?\s*(?:/|每)\s*(?P<million>百万|100万|1000000)?\s*'
    r'(?P<basis>飞行小时|日历小时|小时|fh|ch|h|hour|hours|opid)\s*$',
    re.I,
)

UTIL_UNIT_RE = re.compile(
    r'^\s*(?:1|次)?\s*(?:/|每)\s*(?P<unit>小时|时|h|hr|hour|hours|分钟|分|min|minute|minutes|秒|s|sec|second|seconds|天|日|d|day|days)\s*$',
    re.I,
)


def _to_json_number(dec_val):
    if dec_val == dec_val.to_integral_value():
        return int(dec_val)
    return round(float(dec_val), 9)


def _canonical_alias(unit):
    if not isinstance(unit, str):
        return None
    u = unit.strip()
    if not u:
        return None
    low = u.lower()
    if low in UNIT_ALIASES:
        return UNIT_ALIASES[low]
    for prefix in ('飞行', '日历'):
        if u.startswith(prefix):
            rest = u[len(prefix):].strip().lower()
            if rest in UNIT_ALIASES:
                return prefix + UNIT_ALIASES[rest]
    return u


def _split_time_unit(unit):
    u = unit.strip()
    prefix = ''
    if u.startswith('飞行'):
        prefix, u = '飞行', u[2:].strip()
    elif u.startswith('日历'):
        prefix, u = '日历', u[2:].strip()
    low = u.lower()
    if low in ('fh', 'flight_hour', 'flight_hours'):
        return '飞行', Decimal(1)
    if low in ('ch', 'calendar_hour', 'calendar_hours'):
        return '日历', Decimal(1)
    factor = TIME_TO_HOURS.get(low)
    return (prefix, factor) if factor is not None else (None, None)


def normalize_field_value(value, unit, metadata):
    """Normalize a verified numeric value to the catalog's canonical unit.

    Returns a dict:
      - ok: True if value is ready to write, False if unit cannot be safely normalized
      - value: normalized value (or original value when no conversion applies)
      - unit: canonical unit string or None
      - converted: True if numeric value or unit string changed
      - reason: explanation when ok is False or converted is True
    """
    raw_unit = unit.strip() if isinstance(unit, str) and unit.strip() else None
    dec = numeric_value(value)
    if dec is None:
        return {'ok': True, 'value': value, 'unit': _canonical_alias(raw_unit), 'converted': False, 'reason': ''}

    # 1. Fixed-hour duration/time fields (20 fields in catalog)
    if '小时' in metadata:
        if raw_unit is None:
            return {'ok': True, 'value': value, 'unit': None, 'converted': False, 'reason': ''}
        prefix, factor = _split_time_unit(raw_unit)
        if factor is None:
            return {
                'ok': False,
                'value': value,
                'unit': raw_unit,
                'converted': False,
                'reason': f'单位“{raw_unit}”无法无损换算为标准单位“小时”，需用户确认换算口径',
            }
        target_unit = prefix + '小时'
        norm_val = _to_json_number(dec * factor)
        converted = (norm_val != value) or (target_unit != raw_unit)
        reason = f'单位已统一换算：{value} {raw_unit} → {norm_val} {target_unit}' if converted else ''
        return {'ok': True, 'value': norm_val, 'unit': target_unit, 'converted': converted, 'reason': reason}

    # 2. Failure rate / frequency fields (6 fields in catalog: 每百万 OPID)
    if '每百万 OPID' in metadata:
        if raw_unit is None:
            return {'ok': True, 'value': value, 'unit': None, 'converted': False, 'reason': ''}
        m = RATE_UNIT_RE.fullmatch(raw_unit)
        if not m:
            return {
                'ok': False,
                'value': value,
                'unit': raw_unit,
                'converted': False,
                'reason': f'故障率单位“{raw_unit}”无法无损换算为标准分母“每百万OPID”，需用户确认口径',
            }
        basis_raw = m.group('basis').lower()
        basis_map = {
            '飞行小时': '飞行小时', 'fh': '飞行小时',
            '日历小时': '日历小时', 'ch': '日历小时',
            '小时': '小时', 'h': '小时', 'hour': '小时', 'hours': '小时',
            'opid': 'OPID',
        }
        basis = basis_map[basis_raw]
        scale = Decimal(1) if m.group('million') else Decimal(1_000_000)
        target_unit = f'每百万{basis}'
        norm_val = _to_json_number(dec * scale)
        converted = (norm_val != value) or (target_unit != raw_unit)
        reason = f'单位已统一换算：{value} {raw_unit} → {norm_val} {target_unit}' if converted else ''
        return {'ok': True, 'value': norm_val, 'unit': target_unit, 'converted': converted, 'reason': reason}

    # 3. Utilization rate field (SystemDeployment.UTIL: 1/Hour)
    if '1/Hour' in metadata:
        if raw_unit is None:
            return {'ok': True, 'value': value, 'unit': None, 'converted': False, 'reason': ''}
        m = UTIL_UNIT_RE.fullmatch(raw_unit)
        if not m:
            return {
                'ok': False,
                'value': value,
                'unit': raw_unit,
                'converted': False,
                'reason': f'使用强度单位“{raw_unit}”无法无损换算为标准单位“1/小时”，需用户确认口径',
            }
        unit_part = m.group('unit').lower()
        hours_per_unit = TIME_TO_HOURS[unit_part]
        # rate per unit -> rate per hour = value / hours_per_unit
        norm_val = _to_json_number(dec / hours_per_unit)
        target_unit = '1/小时'
        converted = (norm_val != value) or (target_unit != raw_unit)
        reason = f'单位已统一换算：{value} {raw_unit} → {norm_val} {target_unit}' if converted else ''
        return {'ok': True, 'value': norm_val, 'unit': target_unit, 'converted': converted, 'reason': reason}

    # 4. All other fields (OPID-dependent intervals/ages, distribution params, counts, ratios):
    # Preserve the unit (canonicalizing trivial aliases only) without forcing a clock/basis change.
    alias = _canonical_alias(raw_unit)
    converted = (alias != raw_unit)
    return {'ok': True, 'value': value, 'unit': alias, 'converted': converted, 'reason': ''}
