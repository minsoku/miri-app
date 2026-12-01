"""AI 답의 숫자 검사(0.3): Claude가 쓴 숫자가 리포트(프롬프트에 넣은 계산 결과)나 사용자 질문에 있는지 확인한다.

프롬프트로 '리포트 숫자만 쓰라'고 지시해도 모델이 숫자를 새로 계산하거나 지어낼 수 있다. 그래서 서버가 한 번 더 본다:
리포트에도 질문에도 없는 숫자가 든 항목·문장은 화면에 보내지 않고 뺀다(몇 개 뺐는지는 화면에 알린다).

비교는 단위까지 맞춘다 — 리포트의 '0~100'·'50이 중간' 같은 설명 속 숫자가 '100만원 줄이면'을 통과시키지 않게.
- 금액은 원 단위 값으로 바꿔 비교한다. '1,443만원'·'1443만 원'·'14,430,000원'·'1천443만원'은 같은 금액이고,
  '2천5백만원'·'1억 2,000만원'·'1억5천(=1억 5천만)'·범위 '1~2억원'·'3~5천만원'·'5천~1억원(=5천만~1억)'도 읽는다.
- %·배·기간(개월·달·년 → 개월, 일·주 → 일)·건수(건 — 리포트의 곳·명·개·회도 건수로 침)는 같은 단위의 리포트 숫자와
  비교한다('0.93배'는 '93%'로, '12개월'은 '1년'으로 써도 된다). 기준선 '1배'·'100%'·'1개월'·'1주'·'1일'은 늘 허용한다.
- 리포트가 부호를 붙인 숫자('-51만원'·'−4.0%')를 반대 부호로 쓰면 다른 숫자로 본다(손실을 이익으로 바꾸지 못하게).
  부호 없는 리포트 숫자는 어느 부호로 써도 된다('52만원 줄여야 함' → '(−52만원)').
- 그 밖의 숫자(점·곳 등)는 리포트·질문 어디에든 있으면 된다. 0~10 정수는 단위가 없거나 건수면('세 가지'·'1위'·
  '지원사업 3건') 검사하지 않는다.
- 사용자가 질문에 쓴 숫자: 단위가 있으면 그 값 그대로, 단위 없는 큰 수('월세 200')는 원·만원으로, '5천'·'2백' 같은
  줄임 금액은 만원 단위('5천만원'·'200만원')로도 되받을 수 있다.
못 거르는 것: 리포트에 있는 숫자를 엉뚱한 항목에 붙이는 것(예: 임대료 300만원을 '300만원 줄이면'으로),
'두 배'·'오십만 원'처럼 숫자를 글자로 쓴 것, 숫자 아닌 표현의 오류.
"""
from __future__ import annotations
import math
import re

_N = r"\d[\d,]*(?:\.\d+)?"
_MAGS = "억|천만|백만|십만|만|천|백"
_MAG = rf"(?:{_MAGS})(?!분|화점|큼|약)"                 # '54백분위'·'2백화점'·'3만큼'은 금액이 아니다
_START = r"(?<![\d,.])"                                # 숫자 중간에서 시작하지 않는다(긴 숫자열에서 되짚기 방지)
# 금액: 숫자+단위(뒤에 단위만 더 올 수 있음: '9천 만원', '1억 2,000만원') 또는 숫자+원. 범위의 앞 숫자는 단위 하나까지
MONEY = re.compile(_START + rf"(?:({_N}(?:\s*{_MAG})?)\s*[~∼–-]\s*)?"
                   rf"({_N}\s*{_MAG}(?:\s*(?:{_N}\s*)?{_MAG})*(?:\s*{_N}(?=\s*원))?(?:\s*원)?|{_N}\s*원)")
# '일'은 '54일 때'·'35일 경우'·'54일까요'·'54일지도'처럼 '~이다'로 쓰이면 날짜가 아니다
# ('26일 지급'·'30일 동안'·'90일까지'·'60일 지나면'은 날짜)
_DAY = r"일(?!반|\s*(?:때|경우|까(?!지)|지(?:도|요|는|\s*(?:않|모|몰))|거|텐|테|뿐))"
UNIT = re.compile(_START + rf"(?:({_N})\s*[~∼–-]\s*)?({_N})\s*(%p|%|퍼센트|배|개월|달(?!성)|년|{_DAY}|주(?!의|요|말|차)|건(?!물|강))")
COUNT = re.compile(_START + rf"({_N})\s*(?:곳|명|개(?!월)|회)")       # 리포트의 '360곳'·'3명'도 건수의 근거
UNIT_KIND = {"%p": ("pct", 1), "%": ("pct", 1), "퍼센트": ("pct", 1), "배": ("x", 1), "개월": ("mo", 1), "달": ("mo", 1),
             "년": ("mo", 12), "일": ("d", 1), "주": ("d", 7), "건": ("cnt", 1)}
SIGNS = {"+": "+", "＋": "+", "﹢": "+", "-": "-", "−": "-", "－": "-", "–": "-"}
_UNIT_END = set("원만억천백%배월년일주건곳명개회")                  # 이 글자에 붙은 '-'는 범위('1,356만원-1,443만원')
NUM = re.compile(_N)
SMALL_MAX = 10
# 문장 끝: 마침표·물음표·느낌표 뒤 공백, 또는 줄바꿈('1.45배'의 점은 뒤에 숫자가 붙어 있어 끊지 않는다)
SENTENCE_END = re.compile(r"(?<=[.!?。])\s+|\n+")
LIST_NO = re.compile(r"\d{1,2}\.")                    # 목록 번호('1.')만 남은 조각 → 다음 문장에 붙인다

Allowed = dict[str, set[str]]


def _norm(tok: str) -> str:
    t = tok.replace(",", "")
    if "." in t:
        t = t.rstrip("0").rstrip(".")             # 1.40 → 1.4, 3.0 → 3
    whole, dot, frac = t.partition(".")
    return (whole.lstrip("0") or "0") + dot + frac


def _num(x: float) -> str:
    return _norm(f"{x:.6f}")


def _won(tok: str, inherit: int | None = None) -> int:
    """한국어 금액 → 원. 천·백은 다음 만·억까지 모아 곱한다('2천5백만' = 2,500만). 끝에 남은 천·백은 억 뒤면 만 단위
    ('1억5천' = 1억 5천만), 범위의 앞 숫자면 inherit(뒤 금액의 단위)로 읽는다."""
    total, group, cur, small, eok = 0.0, 0.0, None, False, False
    for m in re.finditer(rf"({_N})|(억|만|천|백|십)", tok):
        if m.group(1):
            if cur is not None:
                group += cur
            cur = float(m.group(1).replace(",", ""))
            continue
        u = m.group(2)
        if u in ("천", "백", "십"):
            group += (1 if cur is None else cur) * {"천": 1000, "백": 100, "십": 10}[u]
            cur, small = None, True
        else:
            total += (group + (cur or 0)) * (10 ** 8 if u == "억" else 10 ** 4)
            group, cur, small, eok = 0.0, None, False, eok or u == "억"
    group += cur or 0
    if group:
        total += group * (inherit or (10 ** 4 if small and eok else 1))
    return round(total) if math.isfinite(total) else -1       # 터무니없이 긴 숫자열은 어떤 근거와도 맞지 않게


def _range_unit(first: str, second: str) -> int | None:
    """범위 앞 숫자에 붙일 단위. 앞에 만·억이 있으면 그대로. 앞이 천·백이면 뒤에 만·억이 있을 때 만
    ('1천~2천만' = 1천만, '5천~1억' = 5천만). 앞이 숫자뿐이면 뒤 숫자 바로 뒤의 단위 묶음('3~5천만' = 3천만,
    '2~3백' = 2백, '1~2억' = 1억) — 단 앞이 뒤보다 커지면 만·억만('500~1천만' = 500만), 그래도 크면 단위 없이."""
    if re.search("[만억]", first):
        return None
    if re.search("[천백]", first):
        return 10 ** 4 if re.search("[만억]", second) else None
    m = re.match(rf"\s*{_N}\s*(천|백|십)?\s*(만|억)?", second)
    big = {"만": 10 ** 4, "억": 10 ** 8, None: 1}[m.group(2)]
    upper, lower = _won(second), float(first.replace(",", ""))
    for mul in ({"천": 1000, "백": 100, "십": 10, None: 1}[m.group(1)] * big, big):
        if mul > 1 and lower * mul <= upper:
            return mul
    return None


def _sign(text: str, start: int) -> str:
    """숫자 앞의 부호('-51만원'·'+ 56%'·'−4.0%'). '2024-2025'·'1,356만원-1,443만원'처럼 숫자·단위에 붙은 빼기표는
    범위다('+'는 늘 부호 — '월 +51만원'의 '월'이 부호를 지우지 못하게)."""
    i = start - 1
    while i >= 0 and text[i] == " ":
        i -= 1
    if i < 0 or text[i] not in SIGNS:
        return ""
    sign = SIGNS[text[i]]
    if sign == "-" and i > 0 and (text[i - 1].isdigit() or text[i - 1] in _UNIT_END):
        return ""
    return sign


def _scan(text: str) -> list[tuple[str, str, str, str, str]]:
    """숫자마다 (종류, 비교할 값, 쓴 숫자, 쓴 글자, 부호). 종류: won(원)·pct·x(배)·mo(개월)·d(일)·cnt(건)·n(그 밖)."""
    out: list[tuple[str, str, str, str, str]] = []
    text = text or ""
    for m in MONEY.finditer(text):
        first, tok = m.group(1), m.group(2)
        out.append(("won", str(_won(tok)), _norm(NUM.search(tok).group()), tok, "" if first else _sign(text, m.start())))
        if first:
            out.append(("won", str(_won(first, _range_unit(first, tok))), _norm(NUM.search(first).group()), first,
                        _sign(text, m.start())))
    text = MONEY.sub(lambda m: " " * len(m.group()), text)          # 찾은 금액은 가려서 아래에서 다시 세지 않는다
    for m in UNIT.finditer(text):
        kind, mul = UNIT_KIND[m.group(3)]
        first, second, sign = m.group(1), m.group(2), _sign(text, m.start())
        for g, sg in ((second, "" if first else sign), (first, sign)):        # 부호는 범위의 앞 숫자에 붙는다
            if g:
                out.append((kind, _num(float(g.replace(",", "")) * mul), _norm(g), g, sg))
    text = UNIT.sub(lambda m: " " * len(m.group()), text)
    out += [("n", _norm(m.group()), _norm(m.group()), m.group(), "") for m in NUM.finditer(text)]
    return out


def _small(kind: str, raw: str) -> bool:
    """검사하지 않는 숫자: 단위가 없거나 건수인 0~10 정수('지원사업 3건'), 기간 기준선 '1'('1개월·1달·1년·1주·1일 기준')
    — 기간은 쓴 숫자로 본다(값으로 7을 허용하면 '7일'도 통과하므로)."""
    if kind in ("mo", "d"):
        return raw == "1"
    return kind in ("n", "cnt") and raw.isdigit() and len(raw) <= 2 and int(raw) <= SMALL_MAX


def tokens(text: str) -> list[tuple[str, str]]:
    return [(kind, sign + v) for kind, v, _, _, sign in _scan(text)]


def _add(allowed: Allowed, kind: str, v: str, sign: str = "") -> None:
    """kind: 부호 상관없이 비교. kind- / kind+: 리포트가 -·+를 붙여 쓴 값, kind0: 부호 없이 쓴 값."""
    allowed.setdefault(kind, set()).add(v)
    allowed.setdefault(kind + (sign or "0"), set()).add(v)


def allowed_numbers(*texts: str, loose: tuple[str, ...] = ()) -> Allowed:
    """근거로 쓸 숫자: texts(리포트·질문)의 숫자를 종류별로. loose(사용자 질문)는 단위를 빼먹은 금액도 되받을 수 있게
    단위 없는 큰 수는 원·만원으로, '5천'·'2백'(원·만·억 없이)은 만원 단위로도 넣는다."""
    allowed: Allowed = {"n": set()}
    for t in texts:
        for kind, v, _, _, sign in _scan(t):
            _add(allowed, kind, v, sign)
            if kind == "x":                          # 0.93배 = 93%
                _add(allowed, "pct", _num(float(v) * 100))
        allowed["n"] |= {_norm(m) for m in NUM.findall(t or "")}
        for m in COUNT.finditer(t or ""):
            _add(allowed, "cnt", _norm(m.group(1)))
    for t in loose:
        for kind, v, raw, tok, _ in _scan(t):
            if kind == "n" and not _small(kind, raw):    # '월세 200' → 200만원, '손님 100명' → 100건
                for k, val in (("won", float(v)), ("won", float(v) * 10 ** 4), ("cnt", float(v))):
                    _add(allowed, k, _num(val))
            elif kind == "won" and not re.search("[원만억]", tok):
                _add(allowed, "won", _num(float(v) * 10 ** 4))
    # 기준선: '0원', '1배에 못 미쳐요', '100%를 넘어요' (기간·건수의 '1'은 _small에서)
    for kind, v in (("won", "0"), ("x", "1"), ("pct", "100")):
        _add(allowed, kind, v)
    return allowed


def ungrounded(text: str, allowed: Allowed) -> list[str]:
    """text에 있지만 근거가 없는 숫자(쓴 그대로). 부호를 쓴 숫자는 리포트가 같은 부호로 쓰거나 부호 없이 쓴 값과만
    맞춘다(리포트의 '-51만원'을 '+51만원'으로 바꾸지 못하게)."""
    bad = set()
    for kind, v, raw, _, sign in _scan(text):
        if _small(kind, raw):
            continue
        if v in (allowed.get(kind, ()) if not sign else allowed.get(kind + sign, set()) | allowed.get(kind + "0", set())):
            continue
        bad.add(sign + raw)
    return sorted(bad)


def filter_items(items: list[str], allowed: Allowed) -> tuple[list[str], int]:
    kept = [s for s in items if not ungrounded(s, allowed)]
    return kept, len(items) - len(kept)


def _units(text: str) -> list[tuple[str, str]]:
    """(문장, 뒤 구분자). 목록 번호만 있는 조각('1.')은 뒤 문장에 붙여 함께 남기거나 함께 뺀다."""
    pieces = re.split(f"({SENTENCE_END.pattern})", (text or "").strip())    # [문장, 구분, 문장, 구분, …, 문장]
    units, carry = [], ""
    for i in range(0, len(pieces), 2):
        part, sep = pieces[i].strip(), pieces[i + 1] if i + 1 < len(pieces) else ""
        if LIST_NO.fullmatch(part) and "\n" not in sep and i + 2 < len(pieces):
            carry = part
            continue
        units.append(((carry + " " + part).strip(), sep))
        carry = ""
    return units


def sentences(text: str) -> list[str]:
    return [p for p, _ in _units(text) if p]


def filter_sentences(text: str, allowed: Allowed) -> tuple[str, int]:
    """근거 없는 숫자가 든 문장을 뺀다. 남은 문장 사이의 줄바꿈은 살린다."""
    out, removed = [], 0
    for part, sep in _units(text):
        if part and ungrounded(part, allowed):
            removed += 1
            part = ""
        if part:
            out.append(part + ("\n" if "\n" in sep else " "))
        elif "\n" in sep and out and not out[-1].endswith("\n"):   # 뺀 문장 뒤 줄바꿈은 앞 문장에 붙여 목록 모양을 지킨다
            out[-1] = out[-1].rstrip(" ") + "\n"
    return "".join(out).strip(), removed
