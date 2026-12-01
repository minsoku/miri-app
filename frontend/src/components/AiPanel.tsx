import { useEffect, useRef, useState } from "react";
import type { AiAdvice, Report } from "../api";
import { useApp } from "../state/app";
import { Spinner, useMounted } from "./ui";

/** 이어지는 질문에 함께 보내는 앞의 문답 수·답 길이(서버 상한과 같게) */
const HISTORY_TURNS = 3;
const HISTORY_ANSWER_MAX = 4000;

/** 이 리포트에서 자주 물을 만한 질문(누르면 AI가 답한다). 리포트 결과에 맞는 것만 고른다 */
export function suggestedQuestions(rep: Report): string[] {
  const be = rep.breakeven, short = be?.achievability_ratio != null && be.achievability_ratio < 1;
  const grade = rep.risk?.risk_grade;
  return [
    "이런 결론이 나온 이유를 쉽게 설명해 주세요",
    ...(rep.risk ? [grade === "고위험" || grade === "높음" ? "폐업 위험이 높게 나온 이유는 뭔가요?" : "폐업 위험은 어느 정도인가요?"] : []),
    ...(be ? [short ? "임대료를 얼마나 낮추면 손익분기를 넘을까요?" : "지금 조건이면 한 달에 얼마나 남나요?"] : []),
    ...(be && (be.owner_salary || 0) > 0 && short ? ["목표 월수입을 낮추면 어떻게 달라지나요?"] : []),
    ...(rep.checklist.length ? ["체크리스트에서 가장 먼저 할 일은 뭔가요?"] : []),
    ...(rep.policies.length ? ["신청해 볼 만한 지원사업은 어떤 건가요?"] : []),
    "계약하기 전에 꼭 확인할 것은 뭔가요?",
  ];
}

/** SB-08 'AI 해설(Claude)': 리포트의 계산 결과를 Claude가 쉬운 말로 풀고, 리포트에 대한 질문에 답한다.
 *  숫자는 분석 엔진이 계산한 값을 옮겨 쓴 것이라 위 카드·체크리스트가 기준이다. 서버에 Claude API 키가 있을 때만 켜진다.
 *  서버는 리포트에 없는 숫자가 든 항목·문장을 빼고 보내며, 뺀 개수를 함께 알려 준다.
 *  리포트가 바뀌면 부모가 key로 새로 그린다(이전 리포트의 해설·질문이 남지 않게). */
export default function AiPanel({ reportId, questions }: { reportId: string; questions: string[] }) {
  const { api, meta } = useApp();
  const mounted = useMounted();
  const [advice, setAdvice] = useState<AiAdvice | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [asking, setAsking] = useState<string | null>(null);   // 지금 답을 기다리는 질문
  const [askErr, setAskErr] = useState<string | null>(null);
  // token: 이어지는 질문에 함께 보낼 확인값(서버가 확인하지 못한 문답은 ""로 두고 다시 보내지 않는다), lost: 앞의 문답을 못 씀
  const [qa, setQa] = useState<{ q: string; a: string; removed: number; token: string; lost: boolean }[]>([]);
  const adviceRef = useRef<HTMLDivElement>(null);
  // 해설이 오면 그 카드로 포커스를 옮긴다('AI 해설 보기' 버튼이 사라져 포커스가 화면 처음으로 빠지지 않게, 스크린리더도 바로 읽게)
  useEffect(() => { if (advice) requestAnimationFrame(() => adviceRef.current?.focus()); }, [advice]);

  if (!meta?.ai_enabled) {
    // 서버 없는 데모에는 AI가 없다는 것만 알린다(키 없는 서버는 기능 자체를 보이지 않음)
    return api.mode === "demo"
      ? <p className="muted small" style={{ marginTop: 12 }}>AI 해설(Claude)은 서버 버전에서 쓸 수 있어요.</p>
      : null;
  }

  async function loadAdvice() {
    if (loading) return;
    setLoading(true); setErr(null);
    try {
      const a = await api.aiAdvice(reportId);
      if (mounted.current) setAdvice(a);
    } catch (e: any) { if (mounted.current) setErr(e.message); } finally { if (mounted.current) setLoading(false); }
  }

  /** 추천 질문을 누르면 묻는다(직접 쓰는 질문 칸은 없음) */
  async function ask(question: string) {
    if (asking) return;
    setAsking(question); setAskErr(null);
    try {
      // 앞의 문답 최근 몇 개를 함께 보내 '그럼 인건비는요?' 같은 이어지는 질문도 알아듣게 한다
      // (서버는 받은 그대로의 문답만 확인해 쓰므로 자르지 않고, 너무 긴 답은 빼고 보낸다)
      const history = qa.filter((x) => x.token && x.a.length <= HISTORY_ANSWER_MAX).slice(-HISTORY_TURNS)
        .map((x) => ({ question: x.q, answer: x.a, token: x.token }));
      const r = await api.aiAsk(reportId, question, history);
      if (!mounted.current) return;
      // 서버가 앞의 문답을 확인하지 못했으면(서버 키가 바뀐 경우 등) 이 답은 이 질문만 보고 한 것 — 알리고, 앞의 문답은 더 보내지 않는다
      const lost = (r.history_used ?? history.length) < history.length;
      setQa((cur) => [...(lost ? cur.map((x) => ({ ...x, token: "" })) : cur),
        { q: question, a: r.answer, removed: r.unverified_removed || 0, token: r.turn_token, lost }]);
    } catch (e: any) { if (mounted.current) setAskErr(e.message); } finally { if (mounted.current) setAsking(null); }
  }

  const left = questions.filter((x) => !qa.some((y) => y.q === x));   // 이미 물어본 질문은 버튼에서 뺀다
  return (
    <section aria-labelledby="ai-title">
      <h2 className="h2" id="ai-title">AI 해설 <span className="muted" style={{ fontWeight: 700 }}>· Claude</span></h2>
      {!advice && (
        <div className="card ai-intro">
          <p className="small" style={{ margin: 0, color: "var(--text-2)" }}>
            이 리포트의 계산 결과를 Claude가 쉬운 말로 풀어 주고, 지금 할 일과 계약 전에 물어볼 것을 정리해 줘요.</p>
          <button className="btn-small" style={{ marginTop: 12 }} onClick={loadAdvice} disabled={loading}>
            {loading ? "해설 만드는 중…" : "AI 해설 보기"}</button>
          {loading && <div className="row small muted" style={{ marginTop: 10 }}><Spinner /> 길면 30초쯤 걸려요</div>}
          {err && <p className="small" role="alert" style={{ color: "var(--red)", margin: "10px 0 0" }}>{err}</p>}
        </div>
      )}
      {advice && (
        <div className="ai-card ai-advice" ref={adviceRef} tabIndex={-1} aria-labelledby="ai-headline">
          <span className="badge solid-blue">AI 해설</span>
          <p id="ai-headline">{advice.headline}</p>
          <h3>이렇게 본 이유</h3>
          <ul>{advice.reasons.map((s, i) => <li key={i}>{s}</li>)}</ul>
          <h3>지금 할 일</h3>
          <ol>{advice.actions.map((s, i) => <li key={i}>{s}</li>)}</ol>
          {advice.questions.length > 0 && <>
            <h3>계약 전에 물어볼 것</h3>
            <ul>{advice.questions.map((s, i) => <li key={i}>{s}</li>)}</ul>
          </>}
          <p className="muted small ai-note">
            {advice.caution ? `${advice.caution} ` : ""}AI가 위 계산 결과를 풀어 쓴 설명이에요 — 숫자는 위 카드와 체크리스트가 기준이에요.
            {advice.unverified_removed ? ` 리포트에 없는 숫자가 들어 있던 ${advice.unverified_removed}개 항목은 뺐어요.` : ""}</p>
        </div>
      )}

      {/* 늘 있는 알림 영역이라 새 답변이 붙으면 스크린리더가 읽는다 */}
      <div role="log" aria-live="polite" aria-relevant="additions">
        {qa.map((x, i) => (
          <div className="card ai-qa" key={i}>
            <div className="small" style={{ fontWeight: 800 }}>Q. {x.q}</div>
            <p className="small" style={{ margin: "6px 0 0", whiteSpace: "pre-wrap", lineHeight: 1.6 }}>{x.a}</p>
            {x.removed > 0 && <p className="muted small" style={{ margin: "6px 0 0" }}>
              리포트에 없는 숫자가 들어 있던 문장 {x.removed}개는 뺐어요.</p>}
            {x.lost && <p className="muted small" style={{ margin: "6px 0 0" }}>
              앞의 문답을 이어받지 못해 이 질문만 보고 답했어요.</p>}
          </div>
        ))}
      </div>
      <div className="ai-ask">
        <h3 className="small" style={{ fontWeight: 800, margin: 0 }}>AI에게 물어볼 만한 질문</h3>
        {left.length > 0 ? (
          <div className="ai-chips">
            {/* 답을 기다리는 동안에도 disabled로 바꾸지 않는다 — 포커스가 버튼에서 빠지지 않게(중복은 ask()가 막음) */}
            {left.map((x) => (
              <button key={x} type="button" className="ai-chip" aria-disabled={!!asking} onClick={() => ask(x)}>
                {asking === x ? <><Spinner /> 답변 중…</> : x}</button>
            ))}
          </div>
        ) : <p className="muted small" style={{ margin: "6px 0 0" }}>준비한 질문을 모두 물어봤어요.</p>}
        {askErr && <p className="small" role="alert" style={{ color: "var(--red)", margin: "8px 0 0" }}>{askErr}</p>}
      </div>
    </section>
  );
}
