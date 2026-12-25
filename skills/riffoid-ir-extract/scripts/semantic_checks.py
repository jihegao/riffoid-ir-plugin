"""Conservative checks: deterministic numeric grounding and limited unit equivalence.

These checks do not prove the quoted evidence refers to the intended field/entity.
"""
from decimal import Decimal, InvalidOperation
import re

CN_DIGITS = {'零':0,'〇':0,'一':1,'二':2,'两':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9}
CN_UNITS = {'十':10,'百':100,'千':1000,'万':10000}
NUMBER = r'(?:\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百千万点半]+)'
TOKEN = re.compile(r'百分之\s*'+NUMBER+r'|'+NUMBER+r'\s*分之\s*'+NUMBER+r'|'+NUMBER+r'\s*%|'+NUMBER)


def chinese_number(text):
    text=text.strip()
    if text=='半': return Decimal('0.5')
    try: return Decimal(text)
    except InvalidOperation: pass
    if '点' in text:
        a,b=text.split('点',1)
        if not b or any(ch not in CN_DIGITS for ch in b): return None
        whole=chinese_number(a or '零')
        return None if whole is None else whole + Decimal('0.'+''.join(str(CN_DIGITS[ch]) for ch in b))
    if not text or any(ch not in CN_DIGITS and ch not in CN_UNITS for ch in text): return None
    if all(ch in CN_DIGITS for ch in text): return Decimal(''.join(str(CN_DIGITS[ch]) for ch in text))
    total=section=current=0
    for ch in text:
        if ch in CN_DIGITS: current=CN_DIGITS[ch]
        elif ch=='万': total+=(section+current or 1)*10000; section=current=0
        else: section+=(current or 1)*CN_UNITS[ch]; current=0
    return Decimal(total+section+current)


def parse_number(text):
    text=re.sub(r'\s+','',text)
    if text.startswith('百分之'):
        x=chinese_number(text[3:]); return None if x is None else x/100
    if text.endswith('%'):
        x=chinese_number(text[:-1]); return None if x is None else x/100
    if '分之' in text:
        denominator,numerator=text.split('分之',1)
        a,b=chinese_number(denominator),chinese_number(numerator)
        return None if a in (None,0) or b is None else b/a
    return chinese_number(text)


def candidates(text):
    return [(m.group(),parse_number(m.group())) for m in TOKEN.finditer(text) if parse_number(m.group()) is not None]


def numeric_value(value):
    if isinstance(value,bool) or not isinstance(value,(int,float,Decimal)): return None
    try:
        result=Decimal(str(value))
        return result if result.is_finite() else None
    except InvalidOperation: return None


TIME_UNITS = {'小时':Decimal(3600),'时':Decimal(3600),'h':Decimal(3600),
              '分钟':Decimal(60),'分':Decimal(60),'min':Decimal(60),
              '秒':Decimal(1),'s':Decimal(1),'天':Decimal(86400),'日':Decimal(86400)}

CALENDAR_RATIO_UNITS = {'年':Decimal(12),'个月':Decimal(1),'月':Decimal(1)}

TOLERANCE_EXPR = re.compile(
    r'(?P<base>'+NUMBER+r')\s*(?P<base_unit>年|个月|月|天|日|小时|时|分钟|分|秒)?\s*'
    r'(?P<op>±|\+/-|\+|-)\s*'
    r'(?P<tol>'+NUMBER+r')\s*(?P<tol_unit>年|个月|月|天|日|小时|时|分钟|分|秒)?'
)


def parse_tolerance_ratios(span):
    """Parse interval ±/+/- tolerance into candidate ATIM/DTIM ratios.

    Bilateral (A±B) yields both ATIM and DTIM candidates (tol/base).
    Unilateral upper (A+B) yields only DTIM; ATIM is None (must not be guessed).
    Unilateral lower (A-B) yields only ATIM; DTIM is None (must not be guessed).
    """
    if not isinstance(span, str):
        return None
    m = TOLERANCE_EXPR.search(span)
    if not m:
        return None
    base = parse_number(m.group('base'))
    tol = parse_number(m.group('tol'))
    if base is None or tol is None or base <= 0 or tol < 0:
        return None
    bu = (m.group('base_unit') or '').strip()
    tu = (m.group('tol_unit') or '').strip()
    if bu and tu and bu != tu:
        if bu in CALENDAR_RATIO_UNITS and tu in CALENDAR_RATIO_UNITS:
            base_scaled = base * CALENDAR_RATIO_UNITS[bu]
            tol_scaled = tol * CALENDAR_RATIO_UNITS[tu]
        elif bu in TIME_UNITS and tu in TIME_UNITS:
            base_scaled = base * TIME_UNITS[bu]
            tol_scaled = tol * TIME_UNITS[tu]
        else:
            return None
    else:
        base_scaled, tol_scaled = base, tol
    ratio = tol_scaled / base_scaled
    op = m.group('op')
    if op in ('±', '+/-'):
        return {'mode': 'bilateral', 'atim': ratio, 'dtim': ratio, 'base': base_scaled, 'tol': tol_scaled}
    if op == '+':
        return {'mode': 'upper_only', 'atim': None, 'dtim': ratio, 'base': base_scaled, 'tol': tol_scaled}
    if op == '-':
        return {'mode': 'lower_only', 'atim': ratio, 'dtim': None, 'base': base_scaled, 'tol': tol_scaled}
    return None

RATE = re.compile(r'^\s*(?P<number>'+NUMBER+r')\s*(?:次)?\s*(?:/|每)\s*(?P<million>百万|100万|1000000)?\s*(?P<basis>飞行小时|日历小时)\s*$')

def rate_value(text):
    """Rates explicitly written per million or per flight/calendar hour."""
    if not isinstance(text,str): return None
    m=RATE.fullmatch(text)
    if not m:return None
    value=parse_number(m.group('number'))
    if value is None:return None
    return (m.group('basis'), value / (Decimal(1000000) if m.group('million') else Decimal(1)))


def time_value(value, unit):
    n=numeric_value(value)
    if n is None or not isinstance(unit,str): return None
    u=unit.strip().lower()
    basis='generic'
    if u.startswith('飞行'): basis='flight'; u=u[2:]
    elif u.startswith('日历'): basis='calendar'; u=u[2:]
    factor=TIME_UNITS.get(u)
    return (basis,n*factor) if factor is not None else None


def equivalent(a,b):
    av,bv=a.get('value'),b.get('value')
    au,bu=(a.get('unit') or '').strip(),(b.get('unit') or '').strip()
    an,bn=numeric_value(av),numeric_value(bv)
    if an is not None and bn is not None:
        ar,br=rate_value(str(av)+' '+au),rate_value(str(bv)+' '+bu)
        if ar and br:return ar==br
        at,bt=time_value(av,au),time_value(bv,bu)
        if at and bt: return at==bt
        return an==bn and au==bu
    return av==bv and au==bu


def inspect_numeric(f, quotes):
    """Return verified/unverified or raise for a demonstrably inconsistent claim."""
    expected=numeric_value(f.get('value'))
    if expected is None: return 'not_numeric'
    span=f.get('source_value')
    if span is not None:
        if not isinstance(span,str) or not span or not any(span in q for q in quotes):
            raise ValueError('source_value 必须逐字出现在引文中')
        tokens=candidates(span)
        source_rate=rate_value(span)
        target_rate=rate_value(str(expected)+' '+(f.get('unit') or ''))
        if source_rate:
            if not target_rate:return 'unverified'
            if source_rate==target_rate:return 'verified'
            raise ValueError('故障率数值或计量基准与引文不一致')
        if f.get('table')=='MaterielPM' and f.get('field')=='PMINT':
            match=TOLERANCE_EXPR.search(span)
            if match:
                base=parse_number(match.group('base'))
                base_unit=(match.group('base_unit') or '').strip()
                suffix=span[match.end():].lstrip('）) \t')
                unit=(f.get('unit') or '').strip()
                if base != expected:raise ValueError('维修周期基准值与原文不一致')
                if unit and (base_unit==unit or (not base_unit and suffix.startswith(unit))):return 'verified'
                return 'unverified'
        if f.get('table')=='MaterielPM' and f.get('field') in ('ATIM','DTIM'):
            tol_info=parse_tolerance_ratios(span)
            if tol_info is not None:
                side='atim' if f.get('field')=='ATIM' else 'dtim'
                derived=tol_info[side]
                if derived is None:
                    raise ValueError('单侧容差无法自动推导该侧比例；不得假设另一侧，请向用户确认')
                if abs(expected-derived)<=Decimal('0.0005'):
                    return 'derived_unconfirmed'
                raise ValueError('容差换算比例与原文容差计算结果不一致')
        if len(tokens)!=1: return 'unverified'
        token,number=tokens[0]
        # A percentage is normalised into a fraction. Other conversions require
        # the source span and target to carry recognised, compatible units.
        tail=span[span.find(token)+len(token):].strip()
        target_unit=(f.get('unit') or '').strip()
        at=time_value(number,tail); bt=time_value(expected,target_unit)
        if at and bt:
            if at==bt: return 'verified'
            if at[0]!=bt[0] and 'generic' in (at[0],bt[0]): return 'unverified'
            raise ValueError('数值与引文不一致')
        if number==expected:
            if target_unit and (not tail or target_unit!=tail):
                # Count nouns and named bases are only auto-verified when equal.
                return 'unverified'
            return 'verified'
        if tail or target_unit: return 'unverified'
        raise ValueError('数值与引文不一致')
    all_numbers=[v for q in quotes for _,v in candidates(q)]
    if all_numbers and expected not in all_numbers:
        # Raw evidence can include an equivalent time value; do not reject if
        # that conversion is plausible, but it must remain unverified.
        target=time_value(expected,f.get('unit'))
        if target and any(n*factor==target[1] for n in all_numbers for factor in TIME_UNITS.values()):
            return 'unverified'
        raise ValueError('数值未出现在引文中；请提供准确 source_value 和换算依据')
    return 'unverified'
