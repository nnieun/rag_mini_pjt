import { useEffect, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { ApiError, askLaw, deleteComplianceRun, listComplianceRuns, reportUrl } from "./api";
import { renderInline, stripHeading } from "./markdown";
import CompliancePanel from "./compliance/CompliancePanel";
import UsageDashboard from "./analytics/UsageDashboard";
import ReferenceGraphPanel from "./references/ReferenceGraphPanel";
import type { AskResponse, ComplianceRun, LawSource } from "./api";
import { statusLabel } from "./compliance/progress";

type IconName = "archive" | "chart" | "graph" | "arrow" | "book" | "check" | "chevron" | "clock" | "close" | "collapse" | "copy" | "external" | "file" | "menu" | "message" | "plus" | "search" | "send" | "sparkle";

const iconPaths: Record<IconName, ReactNode> = {
  archive: <><path d="M3 6h18" /><path d="M5 6v14h14V6" /><path d="M9 10h6" /></>, arrow: <path d="m9 18 6-6-6-6" />,
  book: <><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" /><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2Z" /></>, check: <path d="m5 12 4 4L19 6" />,
  graph: <><circle cx="6" cy="6" r="2.5" /><circle cx="18" cy="8" r="2.5" /><circle cx="9" cy="18" r="2.5" /><path d="M8.3 7 15.6 7.6" /><path d="M7 8.3 8.5 15.6" /><path d="m16.5 10.2-5.8 6" /></>, chart: <><path d="M4 20V10" /><path d="M10 20V4" /><path d="M16 20v-7" /><path d="M3 20h18" /></>, chevron: <path d="m9 18 6-6-6-6" />, clock: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>, close: <><path d="m6 6 12 12" /><path d="m18 6-12 12" /></>, collapse: <path d="m15 18-6-6 6-6" />,
  copy: <><rect x="8" y="8" width="11" height="11" rx="2" /><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" /></>, external: <><path d="M15 4h5v5" /><path d="m20 4-9 9" /><path d="M18 13v6a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h6" /></>,
  file: <><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z" /><path d="M14 2v6h6" /></>, menu: <path d="M4 7h16M4 12h16M4 17h16" />, message: <><path d="M21 15a4 4 0 0 1-4 4H8l-5 3V7a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4Z" /></>, plus: <path d="M12 5v14M5 12h14" />,
  search: <><circle cx="11" cy="11" r="7" /><path d="m20 20-4-4" /></>, send: <><path d="m22 2-7 20-4-9-9-4Z" /><path d="M22 2 11 13" /></>, sparkle: <><path d="m12 3 1.3 3.7L17 8l-3.7 1.3L12 13l-1.3-3.7L7 8l3.7-1.3Z" /></>,
};

function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return <svg aria-hidden="true" fill="none" height={size} viewBox="0 0 24 24" width={size} stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.8">{iconPaths[name]}</svg>;
}

function Citation({ sourceId, active, onClick }: { sourceId: string; active: boolean; onClick: () => void }) {
  return <button className={`citation ${active ? "citation-active" : ""}`} onClick={onClick}><Icon name="file" size={13} />{sourceId}</button>;
}

function formatRunDate(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return `${date.getMonth() + 1}/${date.getDate()} ${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
}

function AnswerBody({ text, selected, onCitation }: { text: string; selected: string; onCitation: (id: string, claim: string) => void }) {
  return <>{text.split(/\n+/).map(stripHeading).filter(Boolean).map((paragraph, index) => <p key={`${index}-${paragraph.slice(0, 12)}`}>{paragraph.split(/(\[S\d+\]|\/reports\/[^\s]+)/g).map((part, partIndex) => {
    const match = part.match(/^\[(S\d+)\]$/);
    const claim = paragraph.replace(/\[S\d+\]/g, "").trim();
    if (match) return <Citation key={`${part}-${partIndex}`} sourceId={match[1]} active={selected === match[1]} onClick={() => onCitation(match[1], claim)} />;
    if (part.startsWith("/reports/")) return <a key={partIndex} href={reportUrl(part)} target="_blank" rel="noreferrer">PDF 다운로드</a>;
    return <span key={partIndex}>{renderInline(part)}</span>;
  })}</p>)}</>;
}

function sourceLocation(source: LawSource) {
  return [source.article, source.paragraph, source.item, source.subitem, source.title].filter(Boolean).join(" · ");
}

function koreanTokens(text: string) {
  return Array.from(new Set((text.toLowerCase().match(/[가-힣a-z0-9]+/g) ?? []).filter((token) => token.length >= 2)));
}

function bestEvidenceSpan(content: string, claim: string, fallback: string) {
  if (!claim.trim()) return "";
  const starts = [0];
  const marker = /[①-⑳]|(?:^|\s)(?:\d+|[가-하])\.\s/g;
  for (const match of content.matchAll(marker)) {
    const offset = match[0].search(/\S/);
    const start = (match.index ?? 0) + Math.max(offset, 0);
    if (start > 0 && !starts.includes(start)) starts.push(start);
  }
  const segments = starts.map((start, index) => ({
    start,
    text: content.slice(start, starts[index + 1] ?? content.length).trim(),
  })).filter((segment) => segment.text.length > 0);
  const claimTokens = koreanTokens(claim);
  let best = { text: fallback.trim(), score: 0 };
  for (const segment of segments) {
    const segmentTokens = new Set(koreanTokens(segment.text));
    const overlap = claimTokens.filter((token) => segmentTokens.has(token));
    const score = overlap.reduce((sum, token) => sum + token.length, 0);
    if (score > best.score) best = { text: segment.text, score };
  }
  return best.score > 0 ? best.text : fallback.trim();
}

function HighlightedSource({ source, expanded, active, claim }: { source: LawSource; expanded: boolean; active: boolean; claim: string }) {
  const visibleContent = expanded
    ? source.content
    : `${source.content.slice(0, 420)}${source.content.length > 420 ? "…" : ""}`;
  const highlight = bestEvidenceSpan(source.content, claim, source.highlight_text ?? "");
  if (!active || !highlight) return <>{visibleContent}</>;

  const start = visibleContent.indexOf(highlight);
  if (start < 0) return <>{visibleContent}</>;
  const end = start + highlight.length;
  return <>{visibleContent.slice(0, start)}<mark>{visibleContent.slice(start, end)}</mark>{visibleContent.slice(end)}</>;
}

const exampleQuestions = ["고영향 인공지능이란 무엇인가요?", "인공지능사업자의 의무 관련 조문을 정리해줘", "투명성 관련 조문을 찾아줘"];

type ConversationTurn = {
  question: string;
  result: AskResponse;
};

type CompletionNotification = {
  question: string;
  result: AskResponse;
  previousTurns: ConversationTurn[];
};

export default function App() {
  const [mode, setMode] = useState<"qa" | "compliance" | "usage" | "references">("qa");
  // 준수 점검 기록: 서버(compliance_runs)에 저장된 최근 점검과, 화면에 연 점검.
  const [complianceRuns, setComplianceRuns] = useState<ComplianceRun[]>([]);
  const [complianceView, setComplianceView] = useState<{ key: number; runId: string | null }>({ key: 0, runId: null });
  const [activeRunId, setActiveRunId] = useState<string | null>(null);
  const [complianceListError, setComplianceListError] = useState("");
  const [screen, setScreen] = useState<"empty" | "answer">("empty");
  const [question, setQuestion] = useState("");
  const [submittedQuestion, setSubmittedQuestion] = useState("");
  const [conversationRoot, setConversationRoot] = useState("");
  const [result, setResult] = useState<AskResponse | null>(null);
  const [previousTurns, setPreviousTurns] = useState<ConversationTurn[]>([]);
  const [resultCache, setResultCache] = useState<Record<string, AskResponse>>({});
  const [recentQuestions, setRecentQuestions] = useState<string[]>([]);
  // 최근 질문(대화의 첫 질문)별로 끝난 턴 전체를 기억한다. 다른 대화에 갔다 와도 후속 질문이 남는다.
  const [conversations, setConversations] = useState<Record<string, ConversationTurn[]>>({});
  const [selectedCitation, setSelectedCitation] = useState("");
  const [selectedClaim, setSelectedClaim] = useState("");
  const [articleOpen, setArticleOpen] = useState("");
  const [processOpen, setProcessOpen] = useState(false);
  const [evidenceOpen, setEvidenceOpen] = useState(true);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [errorBusy, setErrorBusy] = useState<{ retryAfter: number | null } | null>(null);
  const [copied, setCopied] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<string | "all" | null>(null);
  const [completionNotification, setCompletionNotification] = useState<CompletionNotification | null>(null);
  const [showAllSources, setShowAllSources] = useState(false);
  // 근거 패널이 보여 줄 답변. null이면 현재 답변, 숫자면 이전 대화 턴.
  const [evidenceTurn, setEvidenceTurn] = useState<number | null>(null);
  const viewVersion = useRef(0);
  const versionCounter = useRef(0);
  // 답변을 기다리는 새 질문과 그 요청이 붙어 있는 화면 버전. 사이드바에서 다시 누르면
  // 같은 요청에 다시 붙고, 새 요청을 또 보내지 않는다.
  const pendingRequests = useRef(new Map<string, number>());
  const [pendingQuestions, setPendingQuestions] = useState<string[]>([]);

  const runQuestion = async (
    rawQuestion: string,
    refresh = false,
    followUp = false,
    interrupt = false,
  ) => {
    const normalized = rawQuestion.trim();
    if (normalized.length < 2 || (loading && !interrupt)) return;
    // 사이드바에서 다른 질문을 고르면 진행 중인 요청은 화면에서 분리하고
    // 끝나면 완료 알림으로만 알려 줍니다.
    if (interrupt) viewVersion.current = ++versionCounter.current;
    const requestViewVersion = viewVersion.current;
    const completedPreviousTurns = followUp && result && !refresh
      ? [...previousTurns, { question: submittedQuestion, result }]
      : followUp ? previousTurns : [];
    const root = followUp || refresh ? conversationRoot || normalized : normalized;
    const saveConversation = (answer: AskResponse) => setConversations((current) => ({
      ...current,
      [root]: [...completedPreviousTurns, { question: normalized, result: answer }],
    }));
    const history = followUp
      ? completedPreviousTurns.slice(-3).map((turn) => ({
          question: turn.question,
          answer: turn.result.answer.slice(0, 8000),
          source_articles: turn.result.retrieved_articles.slice(0, 30),
        }))
      : [];
    const cacheKey = JSON.stringify({ question: normalized, history });
    const cachedResult = refresh ? undefined : resultCache[cacheKey];

    if (followUp && result && !refresh) {
      setPreviousTurns((current) => [
        ...current,
        { question: submittedQuestion, result },
      ]);
    } else if (!followUp && !refresh) {
      setPreviousTurns([]);
      setConversationRoot(normalized);
    }

    setEvidenceTurn(null);
    setScreen("answer"); setSubmittedQuestion(normalized); setQuestion(""); setError(""); setErrorBusy(null); setEvidenceOpen(true); setShowAllSources(false); setMobileNavOpen(false); setSelectedClaim("");
    if (cachedResult) {
      saveConversation(cachedResult);
      setLoading(false);
      setResult(cachedResult);
      setSelectedCitation(cachedResult.sources[0]?.source_id ?? "");
      setEvidenceOpen(cachedResult.sources.length > 0);
      return;
    }
    setResult(null); setLoading(true);
    if (!followUp) {
      // 답변을 기다리지 않고 바로 최근 질문에 올린다.
      setRecentQuestions((current) => [normalized, ...current.filter((item) => item !== normalized)].slice(0, 5));
      pendingRequests.current.set(normalized, requestViewVersion);
      setPendingQuestions((current) => [...current.filter((item) => item !== normalized), normalized]);
    }
    try {
      const response = await askLaw(
        normalized,
        refresh,
        history,
        conversationRoot || normalized,
      );
      setResultCache((current) => ({ ...current, [cacheKey]: response }));
      saveConversation(response);
      if (viewVersion.current !== requestViewVersion) {
        setCompletionNotification({
          question: normalized,
          result: response,
          previousTurns: completedPreviousTurns,
        });
        return;
      }
      setResult(response); setSelectedCitation(response.sources[0]?.source_id ?? "");
      setEvidenceOpen(response.sources.length > 0);
    } catch (requestError) {
      if (viewVersion.current !== requestViewVersion) return;
      setErrorBusy(requestError instanceof ApiError && requestError.busy ? { retryAfter: requestError.retryAfter } : null);
      setError(requestError instanceof Error ? requestError.message : "백엔드 연결에 실패했습니다.");
    } finally {
      if (!followUp && pendingRequests.current.get(normalized) === requestViewVersion) {
        pendingRequests.current.delete(normalized);
        setPendingQuestions((current) => current.filter((item) => item !== normalized));
      }
      if (viewVersion.current === requestViewVersion) setLoading(false);
    }
  };

  const openRecentQuestion = (item: string) => {
    const pendingVersion = pendingRequests.current.get(item);
    const saved = conversations[item];
    if (pendingVersion === undefined && saved?.length) {
      // 저장된 대화를 후속 질문까지 그대로 다시 연다.
      if (conversationRoot === item && !loading && result === saved[saved.length - 1].result) return;
      viewVersion.current = ++versionCounter.current;
      const last = saved[saved.length - 1];
      setEvidenceTurn(null); setScreen("answer"); setConversationRoot(item);
      setPreviousTurns(saved.slice(0, -1)); setSubmittedQuestion(last.question); setResult(last.result);
      setSelectedCitation(last.result.sources[0]?.source_id ?? ""); setEvidenceOpen(last.result.sources.length > 0);
      setError(""); setErrorBusy(null); setSelectedClaim(""); setShowAllSources(false); setMobileNavOpen(false); setLoading(false);
      return;
    }
    if (pendingVersion === undefined) {
      void runQuestion(item, false, false, true);
      return;
    }
    if (viewVersion.current === pendingVersion) return; // 이미 보고 있는 질문
    // 아직 답변을 만드는 중인 질문이면 그 요청에 다시 붙는다.
    viewVersion.current = pendingVersion;
    setEvidenceTurn(null); setScreen("answer"); setSubmittedQuestion(item); setConversationRoot(item);
    setPreviousTurns([]); setResult(null); setError(""); setErrorBusy(null); setSelectedClaim("");
    setShowAllSources(false); setMobileNavOpen(false); setLoading(true);
  };

  const submitQuestion = (event: FormEvent) => { event.preventDefault(); void runQuestion(question, false, screen === "answer"); };
  const selectCitation = (sourceId: string, claim: string, turn: number | null = null) => {
    const target = turn === null ? result : previousTurns[turn]?.result;
    const sourceIndex = target?.sources.findIndex(
      (source) => source.source_id === sourceId,
    ) ?? -1;
    if (turn !== evidenceTurn) setShowAllSources(false);
    if (sourceIndex >= (target?.displayed_count || 5)) setShowAllSources(true);
    setEvidenceTurn(turn);
    setSelectedCitation(sourceId);
    setSelectedClaim(claim);
    setArticleOpen(sourceId);
    setEvidenceOpen(true);
    window.requestAnimationFrame(() => {
      window.requestAnimationFrame(() => {
        document
          .querySelector<HTMLElement>(`[data-source-id="${sourceId}"]`)
          ?.scrollIntoView({ behavior: "smooth", block: "center" });
      });
    });
  };
  const startNewQuestion = () => { viewVersion.current = ++versionCounter.current; setLoading(false); setEvidenceTurn(null); setScreen("empty"); setQuestion(""); setSubmittedQuestion(""); setConversationRoot(""); setResult(null); setPreviousTurns([]); setError(""); setErrorBusy(null); setMobileNavOpen(false); setEvidenceOpen(false); setShowAllSources(false); setSelectedClaim(""); };
  const openCompletedAnswer = () => {
    if (!completionNotification) return;
    viewVersion.current = ++versionCounter.current;
    setLoading(false);
    setEvidenceTurn(null);
    setScreen("answer");
    setSubmittedQuestion(completionNotification.question);
    setConversationRoot(
      completionNotification.previousTurns[0]?.question
      ?? completionNotification.question,
    );
    setPreviousTurns(completionNotification.previousTurns);
    setResult(completionNotification.result);
    setSelectedCitation(
      completionNotification.result.sources[0]?.source_id ?? "",
    );
    setEvidenceOpen(completionNotification.result.sources.length > 0);
    setShowAllSources(false);
    setCompletionNotification(null);
  };
  const deleteRecentQuestion = (item: string) => {
    setRecentQuestions((current) => current.filter((question) => question !== item));
    setConversations((current) => {
      const next = { ...current };
      delete next[item];
      return next;
    });
    setResultCache((current) => {
      const next = { ...current };
      delete next[item];
      return next;
    });
    if (conversationRoot === item) startNewQuestion();
  };
  const clearRecentQuestions = () => {
    setRecentQuestions([]);
    setConversations({});
    setResultCache({});
    startNewQuestion();
  };
  const confirmDelete = () => {
    if (deleteTarget === "all") clearRecentQuestions();
    else if (deleteTarget?.startsWith("run:")) void removeComplianceRun(deleteTarget.slice(4));
    else if (deleteTarget) deleteRecentQuestion(deleteTarget);
    setDeleteTarget(null);
  };
  const refreshComplianceRuns = () => {
    void listComplianceRuns()
      .then((runs) => { setComplianceRuns(runs); setComplianceListError(""); })
      .catch((reason: Error) => setComplianceListError(reason.message));
  };
  useEffect(() => {
    if (mode === "compliance") refreshComplianceRuns();
  }, [mode]);
  const openComplianceRun = (runId: string | null) => {
    setActiveRunId(runId);
    setComplianceView((current) => ({ key: current.key + 1, runId }));
    setMobileNavOpen(false);
  };
  const onComplianceChange = (run: ComplianceRun) => {
    setActiveRunId(run.run_id);
    setComplianceRuns((current) => [run, ...current.filter((item) => item.run_id !== run.run_id)]
      .sort((a, b) => b.created_at.localeCompare(a.created_at)));
  };
  const removeComplianceRun = async (runId: string) => {
    try {
      await deleteComplianceRun(runId);
      setComplianceRuns((current) => current.filter((item) => item.run_id !== runId));
      if (activeRunId === runId) openComplianceRun(null);
    } catch (reason) {
      setComplianceListError((reason as Error).message);
    }
  };
  const copyAnswer = async () => { if (!result) return; await navigator.clipboard.writeText(result.answer); setCopied(true); window.setTimeout(() => setCopied(false), 1400); };

  const panelResult = evidenceTurn === null ? result : previousTurns[evidenceTurn]?.result ?? null;
  const initialSourceCount = panelResult?.displayed_count || 5;
  const visibleSources = panelResult
    ? (showAllSources ? panelResult.sources : panelResult.sources.slice(0, initialSourceCount))
    : [];
  const remainingSourceCount = panelResult
    ? Math.max(0, panelResult.sources.length - visibleSources.length)
    : 0;

  return <main className="app-shell">
    <header className="topbar"><div className="brand-block"><button className="mobile-icon-button" aria-label="메뉴 열기" onClick={() => setMobileNavOpen(true)}><Icon name="menu" size={20} /></button><div className="brand-mark"><Icon name="book" size={19} /></div><strong className="brand-name">법령리서치 AI</strong></div><div className="source-meta"><span><b>검색 대상</b> AI 기본법 본문</span><i /><span><b>법령 시행일</b> 2026. 7. 21.</span></div></header>
    <div className={`workspace ${mode !== "qa" ? "without-evidence" : screen === "empty" ? "empty-workspace" : ""} ${mode === "qa" && screen === "answer" && result?.sources.length === 0 ? "without-evidence" : ""}`}>
      <aside className={`sidebar ${mobileNavOpen ? "mobile-nav-open" : ""}`}>
        <div className="mobile-sidebar-head"><strong>법령리서치 AI</strong><button aria-label="메뉴 닫기" onClick={() => setMobileNavOpen(false)}><Icon name="close" /></button></div>
        {mode === "compliance"
          ? <button className="new-question" onClick={() => openComplianceRun(null)}><Icon name="plus" />새 점검</button>
          : <button className="new-question" onClick={() => { setMode("qa"); startNewQuestion(); }}><Icon name="plus" />새 질문</button>}
        <nav className="primary-nav"><button className={`nav-item ${mode === "qa" ? "active" : ""}`} onClick={() => { setMode("qa"); setMobileNavOpen(false); }}><Icon name="message" />질문 기록</button><button className={`nav-item ${mode === "compliance" ? "active" : ""}`} onClick={() => { setMode("compliance"); setMobileNavOpen(false); }}><Icon name="check" />준수 점검</button><button className={`nav-item ${mode === "usage" ? "active" : ""}`} onClick={() => { setMode("usage"); setMobileNavOpen(false); }}><Icon name="chart" />사용량 분석</button><button className={`nav-item ${mode === "references" ? "active" : ""}`} onClick={() => { setMode("references"); setMobileNavOpen(false); }}><Icon name="graph" />조문 관계</button></nav>
        {mode === "compliance" && <div className="recent-section"><div className="recent-section-head"><div className="section-label">최근 점검</div></div>{complianceListError && <p className="recent-empty">{complianceListError}</p>}{!complianceListError && complianceRuns.length === 0 && <p className="recent-empty">아직 점검 기록이 없습니다.</p>}{complianceRuns.map((item) => <div className={`recent-item-row ${activeRunId === item.run_id ? "selected" : ""}`} key={item.run_id}><button className="recent-item" onClick={() => openComplianceRun(item.run_id)}><span>{item.title || "제목 없는 점검"}</span><small className={item.status === "queued" || item.status === "running" ? "recent-pending" : ""}>{statusLabel(item.status)}{item.high_impact ? ` · 고영향 ${item.high_impact === "yes" ? "해당" : item.high_impact === "no" ? "해당 없음" : "보류"}` : ""} · {formatRunDate(item.created_at)}</small></button>{item.status !== "queued" && item.status !== "running" && <button className="recent-delete" aria-label={`${item.title ?? "점검"} 삭제`} title="점검 기록 삭제" onClick={() => setDeleteTarget(`run:${item.run_id}`)}><Icon name="close" size={14} /></button>}</div>)}</div>}
        {mode === "qa" && <div className="recent-section"><div className="recent-section-head"><div className="section-label">최근 질문</div>{recentQuestions.length > 0 && <button onClick={() => setDeleteTarget("all")}>전체 삭제</button>}</div>{recentQuestions.length === 0 && <p className="recent-empty">아직 질문 기록이 없습니다.</p>}{recentQuestions.map((item) => <div className={`recent-item-row ${conversationRoot === item ? "selected" : ""}`} key={item}><button className="recent-item" onClick={() => openRecentQuestion(item)}><span>{item}</span><small className={pendingQuestions.includes(item) ? "recent-pending" : ""}>{pendingQuestions.includes(item) ? "답변 작성 중…" : "이 세션"}</small></button><button className="recent-delete" aria-label={`${item} 삭제`} title="질문 기록 삭제" onClick={() => setDeleteTarget(item)}><Icon name="close" size={14} /></button></div>)}</div>}
        <div className="sidebar-status"><div><span className={`status-dot ${error ? "status-error" : ""}`} />{error ? "백엔드 연결 확인 필요" : "법령 데이터 연결"}</div><p>대한민국 국가법령정보센터<br />법령 원문 기준</p></div>
      </aside>
      {mobileNavOpen && <button className="scrim" aria-label="메뉴 닫기" onClick={() => setMobileNavOpen(false)} />}
      {mode === "references" ? <section className="conversation"><div className="conversation-inner reference-inner"><ReferenceGraphPanel /></div></section> : mode === "usage" ? <section className="conversation"><div className="conversation-inner"><UsageDashboard /></div></section> : mode === "compliance" ? <section className="conversation"><div className="conversation-inner"><CompliancePanel key={complianceView.key} initialRunId={complianceView.runId} onChange={onComplianceChange} /></div></section> : <section className={`conversation ${screen === "empty" ? "empty-conversation" : ""}`}>
        {screen === "empty" ? <div className="empty-state">
          <div className="empty-hero"><div className="empty-icon"><Icon name="book" size={25} /></div><span className="empty-eyebrow">AI 기본법 법령 리서치</span><h1>AI 기본법, 조문 근거와<br />함께 확인하세요.</h1><p>궁금한 의무나 서비스 상황을 입력하면 관련 조문을 찾아<br className="desktop-break" /> 원문과 함께 답변해 드립니다.</p></div>
          <form className="empty-search" onSubmit={submitQuestion}><div className="empty-input-wrap"><Icon name="search" size={19} /><input aria-label="새 질문" autoFocus onChange={(event) => setQuestion(event.target.value)} placeholder="궁금한 의무나 서비스 상황을 입력하세요" value={question} /><button aria-label="질문 보내기" disabled={loading} type="submit"><Icon name="send" size={17} /></button></div><div className="empty-input-meta"><span><Icon name="check" size={13} />AI 기본법 본문에서만 검색합니다</span><span>Enter로 질문하기</span></div></form>
          <div className="example-section"><div className="example-label">이런 질문을 해보세요</div><div className="example-list">{exampleQuestions.map((example, index) => <button key={example} onClick={() => void runQuestion(example)}><span>{String(index + 1).padStart(2, "0")}</span><strong>{example}</strong><Icon name="arrow" size={16} /></button>)}</div></div>
          <div className="empty-source-card"><div className="empty-source-title"><Icon name="archive" size={17} /><div><strong>현재 검색 범위</strong><span>답변 생성에 사용하는 법령 데이터</span></div></div><div className="empty-source-grid"><div><span>검색 대상</span><strong>AI 기본법 본문</strong></div><div><span>법령 시행일</span><strong>2026. 7. 21.</strong></div><div><span>검색 방식</span><strong>Hybrid RAG</strong></div></div><p><Icon name="file" size={13} />검색된 법령 원문만 근거로 답변합니다.</p></div>
        </div> : <div className="conversation-inner">
          {previousTurns.map((turn, turnIndex) => <div className="conversation-turn" key={`${turnIndex}-${turn.question}`}>
            <div className="question-header"><div><span className="eyebrow">질문</span><h1>{turn.question}</h1></div></div>
            <article className="answer-card"><div className="answer-heading"><div className="ai-mark"><Icon name="sparkle" size={18} /></div><div><span>AI 답변</span><small>{turn.result.sources.length > 0 ? `조문 근거 ${turn.result.sources.length}개를 확인했습니다` : "AI 기본법 근거에서 답을 확인하지 못했습니다"}</small></div></div><div className="answer-content"><h2>근거 기반 답변</h2><AnswerBody text={turn.result.answer} selected={evidenceTurn === turnIndex ? selectedCitation : ""} onCitation={(sourceId, claim) => selectCitation(sourceId, claim, turnIndex)} /><div className="answer-note"><strong>안내</strong><p>검색된 AI 기본법 원문 기반 답변이며 법률 자문을 대신하지 않습니다.</p></div></div></article>
          </div>)}
          <div className="question-header"><div><span className="eyebrow">질문</span><h1>{submittedQuestion}</h1></div></div>
          <article className="answer-card"><div className="answer-heading"><div className="ai-mark"><Icon name="sparkle" size={18} /></div><div><span>AI 답변</span><small>{loading ? "관련 법령을 검색하고 있습니다" : result ? (result.sources.length > 0 ? `조문 근거 ${result.sources.length}개를 확인했습니다` : "AI 기본법 근거에서 답을 확인하지 못했습니다") : "답변을 생성하지 못했습니다"}</small></div></div><div className="answer-content">
            {loading && <div className="loading-state"><span className="loading-spinner" />근거를 검색하고 답변을 작성하는 중입니다…</div>}
            {error && <div className={`error-state ${errorBusy ? "busy-state" : ""}`}><strong>{errorBusy ? "잠시만 기다려 주세요" : "연결 오류"}</strong><p>{error}{errorBusy?.retryAfter ? ` (약 ${errorBusy.retryAfter}초 뒤)` : ""}</p><button onClick={() => void runQuestion(submittedQuestion, false, previousTurns.length > 0)}>다시 시도</button></div>}
            {result && <><h2>근거 기반 답변</h2><AnswerBody text={result.answer} selected={evidenceTurn === null ? selectedCitation : ""} onCitation={(sourceId, claim) => selectCitation(sourceId, claim)} /><div className="answer-note"><strong>안내</strong><p>검색된 AI 기본법 원문 기반 답변이며 법률 자문을 대신하지 않습니다.</p></div></>}
          </div>{result && <div className="answer-footer"><div><button onClick={() => void copyAnswer()}><Icon name={copied ? "check" : "copy"} size={16} />{copied ? "복사됨" : "답변 복사"}</button><button onClick={() => void runQuestion(submittedQuestion, true, previousTurns.length > 0)}><Icon name="search" size={15} />다시 검색</button></div><span>{result.method}{result.cache_hit ? " · PostgreSQL Cache" : ""}</span></div>}</article>
          {result && <div className="process-panel"><button className="process-trigger" onClick={() => setProcessOpen(!processOpen)}><span><Icon name="check" size={16} />검색 과정 보기</span><span className="process-summary">검색 조문 {result.retrieved_articles.length}개 · {result.sources.length > 0 ? `근거 ${result.sources.length}개` : "답변 근거 없음"} · {result.cache_hit ? `기존 검색 ${(result.processing_ms / 1000).toFixed(1)}초 · 캐시 조회 ${(result.elapsed_ms / 1000).toFixed(1)}초` : `${(result.elapsed_ms / 1000).toFixed(1)}초`}</span><Icon name="chevron" size={16} /></button>{processOpen && <div className="process-detail">{previousTurns.length > 0 && result.resolved_question && result.resolved_question !== submittedQuestion && <div><span>↳</span><p><b>후속 질문으로 처리</b><small>이전 대화를 보고 "{result.resolved_question}"(으)로 검색</small></p></div>}<div><span>1</span><p><b>Hybrid 검색</b><small>Dense와 BM25 결과를 RRF로 결합</small></p></div>{result.method.includes("Reranking") && <div><span>2</span><p><b>정의형 조건부 리랭킹</b><small>정의 질문의 후보 조문을 Qwen으로 재정렬</small></p></div>}<div><span>{result.method.includes("Reranking") ? 3 : 2}</span><p><b>부모 조문 확장</b><small>검색 청크를 전체 조문 근거로 연결</small></p></div><div><span>{result.method.includes("Reranking") ? 4 : 3}</span><p><b>근거 기반 답변</b><small>근거에 없는 내용은 추측하지 않음</small></p></div></div>}</div>}
        </div>}
        {screen === "answer" && <form className="composer-wrap" onSubmit={submitQuestion}><div className="composer"><input aria-label="후속 질문" disabled={loading} onChange={(event) => setQuestion(event.target.value)} placeholder="후속 질문을 입력하세요" value={question} /><button aria-label="질문 보내기" className="send-button" disabled={loading} type="submit"><Icon name="send" size={17} /></button><span>AI 기본법 본문에서 근거를 찾아 답합니다</span></div></form>}
      </section>}
      {mode === "qa" && screen === "answer" && panelResult && panelResult.sources.length > 0 && !evidenceOpen && <button className="evidence-restore" onClick={() => setEvidenceOpen(true)}><Icon name="file" size={17} />근거 조문 <span>{panelResult.sources.length}</span></button>}
      {mode === "qa" && screen === "answer" && panelResult && panelResult.sources.length > 0 && <aside className={`evidence-panel ${evidenceOpen ? "evidence-open" : ""}`}><div className="evidence-header"><div><h2>근거 조문</h2><span>{evidenceTurn === null ? "현재 검색에서" : `이전 질문 "${previousTurns[evidenceTurn]?.question.slice(0, 20)}"의`} 관련 근거 {panelResult.total_relevant || panelResult.sources.length}개</span></div><button aria-label="근거 패널 닫기" onClick={() => setEvidenceOpen(false)}><Icon name="collapse" /></button></div><div className="evidence-tabs"><button className="active">인용 근거 <span>{panelResult.total_relevant || panelResult.sources.length}</span></button></div><div className="evidence-scroll">{visibleSources.map((source, index) => <article aria-current={selectedCitation === source.source_id ? "true" : undefined} className={`evidence-card ${selectedCitation === source.source_id ? "selected" : ""}`} data-source-id={source.source_id} key={source.source_id} onClick={() => { setSelectedCitation(source.source_id); setSelectedClaim(""); }}><div className="evidence-card-top"><span className="source-number">{index + 1}</span><span className="used-badge"><Icon name="check" size={11} />{source.source_id}</span></div><div className="law-name">인공지능 발전과 신뢰 기반 조성 등에 관한 기본법</div><div className="law-path">{sourceLocation(source)}</div><h3>{source.article}{source.title ? `(${source.title})` : ""}</h3><blockquote><HighlightedSource source={source} expanded={articleOpen === source.source_id} active={selectedCitation === source.source_id} claim={selectedClaim} /></blockquote>{source.content.length > 420 && <button className="full-article-button" onClick={(event) => { event.stopPropagation(); setArticleOpen(articleOpen === source.source_id ? "" : source.source_id); }}><Icon name="book" size={16} />{articleOpen === source.source_id ? "원문 접기" : "원문 전체 보기"}<Icon name="chevron" size={15} /></button>}<a href="https://www.law.go.kr/법령/인공지능발전과신뢰기반조성등에관한기본법" target="_blank" rel="noreferrer">국가법령정보센터에서 보기 <Icon name="external" size={14} /></a></article>)}{remainingSourceCount > 0 && <button className="more-sources-button" onClick={() => setShowAllSources(true)}>나머지 {remainingSourceCount}개 조문 보기 <Icon name="chevron" size={15} /></button>}<div className="source-notice"><Icon name="clock" size={16} /><p><b>원문 확인 안내</b><span>최신 개정 여부는 국가법령정보센터에서 다시 확인하세요.</span></p></div></div></aside>}
    </div>
    {completionNotification && (
      <div className="completion-toast" role="status">
        <button className="completion-toast-body" onClick={openCompletedAnswer}>
          <span className="completion-toast-icon"><Icon name="check" size={16} /></span>
          <span><strong>답변이 완료되었습니다</strong><small>{completionNotification.question}</small></span>
        </button>
        <button className="completion-toast-close" aria-label="알림 닫기" onClick={() => setCompletionNotification(null)}><Icon name="close" size={14} /></button>
      </div>
    )}
    {deleteTarget && (
      <div
        className="confirm-overlay"
        role="presentation"
        onMouseDown={() => setDeleteTarget(null)}
      >
        <div
          className="confirm-dialog"
          role="alertdialog"
          aria-modal="true"
          aria-labelledby="delete-confirm-title"
          onMouseDown={(event) => event.stopPropagation()}
        >
          <div className="confirm-icon">
            <Icon name="archive" size={20} />
          </div>

          <h2 id="delete-confirm-title">
            {deleteTarget === "all"
              ? "전체 질문을 삭제할까요?"
              : deleteTarget.startsWith("run:") ? "이 점검 기록을 삭제할까요?" : "이 질문을 삭제할까요?"}
          </h2>

          <p>
            {deleteTarget === "all" ? (
              <>
                기존 질문들이 모두 삭제됩니다.
                <br />
                삭제하시겠습니까?
              </>
            ) : deleteTarget.startsWith("run:") ? (
              <>
                점검 결과가 서버에서 삭제되어 다시 열 수 없습니다.
                <br />
                삭제하시겠습니까?
              </>
            ) : (
              <>
                선택한 질문과 저장된 화면 결과가 삭제됩니다.
                <br />
                삭제하시겠습니까?
              </>
            )}
          </p>

          <div className="confirm-actions">
            <button
              className="confirm-cancel"
              onClick={() => setDeleteTarget(null)}
            >
              아니오
            </button>
            <button
              className="confirm-delete"
              autoFocus
              onClick={confirmDelete}
            >
              예
            </button>
          </div>
        </div>
      </div>
    )}
  </main>;
}
