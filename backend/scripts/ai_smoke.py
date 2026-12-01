"""AI 해설(Claude) 실제 호출 점검 — 서버에 Claude API 키를 넣은 뒤 한 번 돌려 본다.

실행: (서버 실행 중) python scripts/ai_smoke.py [BASE_URL]      기본 http://127.0.0.1:8000
강남구 커피(목표 월수입 300만원) 리포트를 새로 만들고 AI 해설 → 질문 → 이어지는 질문을 차례로 불러 결과·걸린 시간을 보여 준다.
새 리포트라 해설 1회 + 질문 2회 = Claude 호출 3번(요금 발생)이고, 서버의 AI 호출 상한도 3만큼 쓴다.
"""
import json
import sys
import time
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/") + "/api/v1"
ANALYSIS = {"area_code": "11680", "place_name": "강남역", "lat": 37.4981, "lng": 127.028, "radius_m": 500,
            "budget": 80_000_000, "monthly_rent_limit": 3_000_000, "labor_cost": 2_500_000, "business_goal": "안정형",
            "interests": ["CS100010"]}


def call(method: str, path: str, body: dict | None = None, timeout: float = 180) -> dict:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        err = json.loads(e.read() or b"{}").get("error", {})
        sys.exit(f"실패: {method} {path} → {e.code} {err.get('code')} {err.get('message')}")
    except urllib.error.URLError as e:
        sys.exit(f"서버에 연결하지 못했어요({BASE}): {e.reason} — 서버를 먼저 실행해 주세요")


def timed(label: str, fn):
    t = time.monotonic()
    out = fn()
    print(f"\n[{label}] {time.monotonic() - t:.1f}초")
    return out


def main():
    meta = call("GET", "/meta")
    if not meta.get("ai_enabled"):
        sys.exit("AI가 꺼져 있어요 — 서버 환경에 MIRI_ANTHROPIC_API_KEY(또는 ANTHROPIC_API_KEY)를 넣고 서버를 다시 시작해 주세요")
    a = call("POST", "/analyses", ANALYSIS)
    be = call("POST", f"/analyses/{a['id']}/breakeven", {"industry_code": "CS100010", "owner_salary": 3_000_000})
    rep = call("POST", f"/analyses/{a['id']}/reports", {"industry_code": "CS100010", "break_even_id": be["id"]})
    print(f"리포트 {rep['id']} — {rep['one_line_summary']}")

    adv = timed("AI 해설", lambda: call("POST", f"/reports/{rep['id']}/ai/advice"))
    print(f"모델 {adv['model']} · 저장된 해설 재사용 {adv['cached']} · 숫자 검사로 뺀 항목 {adv.get('unverified_removed', 0)}개")
    print("결론:", adv["headline"])
    for k, name in (("reasons", "근거"), ("actions", "할 일"), ("questions", "물어볼 것")):
        for s in adv[k]:
            print(f"  {name}: {s}")
    print("한계:", adv["caution"])

    history = []
    for q in ("임대료를 얼마나 낮추면 손익분기를 넘을까요?", "그럼 인건비는요?"):
        r = timed(f"질문: {q}", lambda: call("POST", f"/reports/{rep['id']}/ai/ask", {"question": q, "history": history}))
        print(r["answer"])
        print(f"(숫자 검사로 뺀 문장 {r.get('unverified_removed', 0)}개 · 이어받은 앞의 문답 {r.get('history_used', 0)}개)")
        history.append({"question": q, "answer": r["answer"], "token": r["turn_token"]})
    print("\n점검 끝: AI 해설·질문·이어지는 질문 모두 응답했어요")


if __name__ == "__main__":
    main()
