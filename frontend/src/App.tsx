import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";

type ArticleStatus = "new" | "extracted" | "summarized" | "embedded" | "failed";
type SearchMode = "keyword" | "semantic" | "hybrid";
type PipelineMode = "ingest" | "resummarize" | null;

interface SummaryPayload {
  tldr?: string;
  key_points?: string[];
  takeaways?: string[];
  glossary?: Array<{ term?: string; definition?: string }>;
}

interface ArticleListItem {
  id: string;
  url: string;
  status: ArticleStatus;
  updated_at: string;
  tldr: string | null;
}

interface ArticleDetail {
  id: string;
  url: string;
  status: ArticleStatus;
  summary_json: SummaryPayload | null;
  created_at: string;
  updated_at: string;
  tldr: string | null;
  last_error: string | null;
}

interface ArticleUpsertResponse {
  id: string;
  url: string;
  status: ArticleStatus;
  updated_at: string;
  tldr: string | null;
  existing: boolean;
}

interface SearchResult {
  id: string;
  url: string;
  status: ArticleStatus;
  tldr: string | null;
  score: number;
}

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "";
const POLL_INTERVAL_MS = 3_000;
const TERMINAL_STATUSES = new Set<ArticleStatus>(["embedded", "failed"]);
const RESUMMARIZE_TERMINAL_STATUSES = new Set<ArticleStatus>(["summarized", "embedded", "failed"]);

const statusBadgeClasses: Record<ArticleStatus, string> = {
  new: "bg-slate-200 text-slate-700",
  extracted: "bg-sky-200 text-sky-700",
  summarized: "bg-amber-200 text-amber-700",
  embedded: "bg-emerald-200 text-emerald-700",
  failed: "bg-rose-200 text-rose-700"
};

const statusLabels: Record<ArticleStatus, string> = {
  new: "new(신규)",
  extracted: "extracted(추출)",
  summarized: "summarized(요약)",
  embedded: "embedded(임베딩)",
  failed: "failed(실패)"
};

const modeLabels: Record<SearchMode, string> = {
  keyword: "Keyword(키워드)",
  semantic: "Semantic(시맨틱)",
  hybrid: "Hybrid(하이브리드)"
};

function buildApiUrl(path: string): string {
  if (!API_BASE_URL) {
    return path;
  }
  const normalizedBase = API_BASE_URL.endsWith("/") ? API_BASE_URL.slice(0, -1) : API_BASE_URL;
  return `${normalizedBase}${path}`;
}

async function readError(response: Response): Promise<string> {
  try {
    const payload = (await response.json()) as {
      detail?:
        | string
        | {
            message?: string;
            hint?: string;
            error?: string;
          };
    };
    if (typeof payload.detail === "string" && payload.detail.length > 0) {
      return payload.detail;
    }
    if (payload.detail && typeof payload.detail === "object") {
      const message = payload.detail.message ?? "Request failed";
      const hint = payload.detail.hint ? ` (${payload.detail.hint})` : "";
      const error = payload.detail.error ? ` [${payload.detail.error}]` : "";
      return `${message}${hint}${error}`;
    }
  } catch {
    // Keep fallback error below.
  }
  return `Request failed (${response.status})`;
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(buildApiUrl(path), init);
  if (!response.ok) {
    throw new Error(await readError(response));
  }
  return (await response.json()) as T;
}

async function requestNoContent(path: string, init?: RequestInit): Promise<void> {
  const response = await fetch(buildApiUrl(path), init);
  if (!response.ok) {
    throw new Error(await readError(response));
  }
}

function formatDate(value: string): string {
  return new Date(value).toLocaleString();
}

function normalizeStringList(value: unknown): string[] {
  if (!Array.isArray(value)) {
    return [];
  }
  return value.filter((item): item is string => typeof item === "string" && item.length > 0);
}

export default function App() {
  const [ingestUrl, setIngestUrl] = useState("");
  const [ingestLoading, setIngestLoading] = useState(false);
  const [ingestMessage, setIngestMessage] = useState<string | null>(null);
  const [existingArticleId, setExistingArticleId] = useState<string | null>(null);

  const [articles, setArticles] = useState<ArticleListItem[]>([]);
  const [articlesLoading, setArticlesLoading] = useState(false);
  const [articlesError, setArticlesError] = useState<string | null>(null);
  const [deletingArticleId, setDeletingArticleId] = useState<string | null>(null);

  const [selectedArticleId, setSelectedArticleId] = useState<string | null>(null);
  const [selectedArticle, setSelectedArticle] = useState<ArticleDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [pipelineMode, setPipelineMode] = useState<PipelineMode>(null);
  const [resummarizeLoading, setResummarizeLoading] = useState(false);
  const [resummarizeMessage, setResummarizeMessage] = useState<string | null>(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [searchMode, setSearchMode] = useState<SearchMode>("hybrid");
  const [searchResults, setSearchResults] = useState<SearchResult[]>([]);
  const [searchLoading, setSearchLoading] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);

  const loadArticles = useCallback(async (silent = false) => {
    if (!silent) {
      setArticlesLoading(true);
    }
    setArticlesError(null);
    try {
      const payload = await requestJson<ArticleListItem[]>("/api/v1/articles?limit=50&offset=0");
      setArticles(payload);
    } catch (error) {
      setArticlesError(
        error instanceof Error
          ? error.message
          : "아티클 목록을 불러오지 못했습니다."
      );
    } finally {
      if (!silent) {
        setArticlesLoading(false);
      }
    }
  }, []);

  const loadArticle = useCallback(async (articleId: string, silent = false) => {
    if (!silent) {
      setDetailLoading(true);
    }
    setDetailError(null);
    try {
      const payload = await requestJson<ArticleDetail>(`/api/v1/articles/${articleId}`);
      setSelectedArticle(payload);
    } catch (error) {
      setDetailError(
        error instanceof Error
          ? error.message
          : "상세 정보를 불러오지 못했습니다."
      );
    } finally {
      if (!silent) {
        setDetailLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    void loadArticles();
  }, [loadArticles]);

  useEffect(() => {
    if (!selectedArticleId) {
      setSelectedArticle(null);
      setDetailError(null);
      setResummarizeMessage(null);
      setPipelineMode(null);
      return;
    }
    void loadArticle(selectedArticleId);
  }, [loadArticle, selectedArticleId]);

  useEffect(() => {
    if (!selectedArticleId) {
      return;
    }

    const currentStatus = selectedArticle?.status;
    const shouldStopPolling = currentStatus
      ? pipelineMode === "ingest"
        ? TERMINAL_STATUSES.has(currentStatus)
        : pipelineMode === "resummarize"
          ? RESUMMARIZE_TERMINAL_STATUSES.has(currentStatus)
          : TERMINAL_STATUSES.has(currentStatus) || currentStatus === "summarized"
      : false;

    if (shouldStopPolling) {
      if (pipelineMode === "resummarize" && currentStatus) {
        if (currentStatus === "failed") {
          setResummarizeMessage("한국어 요약 작업이 실패했습니다.");
        } else {
          setResummarizeMessage("한국어 요약이 완료되었습니다.");
        }
      }
      if (pipelineMode !== null) {
        setPipelineMode(null);
      }
      return;
    }

    const timerId = window.setInterval(() => {
      void loadArticle(selectedArticleId, true);
      void loadArticles(true);
    }, POLL_INTERVAL_MS);

    return () => {
      window.clearInterval(timerId);
    };
  }, [loadArticle, loadArticles, pipelineMode, selectedArticle, selectedArticleId]);

  const summary = selectedArticle?.summary_json ?? null;
  const keyPoints = normalizeStringList(summary?.key_points);
  const takeaways = normalizeStringList(summary?.takeaways);
  const glossary = useMemo(() => {
    if (!Array.isArray(summary?.glossary)) {
      return [];
    }
    return summary.glossary.filter(
      (item): item is { term: string; definition: string } =>
        Boolean(item) &&
        typeof item.term === "string" &&
        item.term.length > 0 &&
        typeof item.definition === "string" &&
        item.definition.length > 0
    );
  }, [summary]);

  const handleIngest = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!ingestUrl.trim()) {
      return;
    }

    setIngestLoading(true);
    setIngestMessage(null);
    setExistingArticleId(null);

    try {
      const payload = await requestJson<ArticleUpsertResponse>("/api/v1/articles", {
        method: "POST",
        headers: {
          "Content-Type": "application/json"
        },
        body: JSON.stringify({ url: ingestUrl.trim() })
      });

      setSelectedArticleId(payload.id);
      if (payload.existing) {
        setExistingArticleId(payload.id);
        setIngestMessage("이미 존재하는 아티클입니다.");
      } else {
        setIngestMessage("수집 작업을 시작했습니다.");
        setIngestUrl("");
      }
      setPipelineMode("ingest");

      await Promise.all([loadArticles(true), loadArticle(payload.id)]);
    } catch (error) {
      setIngestMessage(
        error instanceof Error
          ? error.message
          : "아티클 수집을 시작하지 못했습니다."
      );
    } finally {
      setIngestLoading(false);
    }
  };

  const handleSearch = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!searchQuery.trim()) {
      setSearchResults([]);
      return;
    }

    setSearchLoading(true);
    setSearchError(null);
    try {
      const params = new URLSearchParams({
        q: searchQuery.trim(),
        mode: searchMode
      });
      const payload = await requestJson<SearchResult[]>(`/api/v1/search?${params.toString()}`);
      setSearchResults(payload);
    } catch (error) {
      setSearchError(
        error instanceof Error
          ? error.message
          : "검색을 실행하지 못했습니다."
      );
    } finally {
      setSearchLoading(false);
    }
  };

  const handleDeleteArticle = async (articleId: string) => {
    if (!window.confirm("이 아티클과 관련 작업을 모두 삭제할까요?")) {
      return;
    }

    setDeletingArticleId(articleId);
    setArticlesError(null);

    try {
      await requestNoContent(`/api/v1/articles/${articleId}`, { method: "DELETE" });
      if (selectedArticleId === articleId) {
        setSelectedArticleId(null);
        setSelectedArticle(null);
      }
      await loadArticles(true);
    } catch (error) {
      setArticlesError(
        error instanceof Error
          ? error.message
          : "아티클을 삭제하지 못했습니다."
      );
    } finally {
      setDeletingArticleId(null);
    }
  };

  const handleResummarize = async () => {
    if (!selectedArticleId) {
      return;
    }

    setResummarizeLoading(true);
    setResummarizeMessage(null);
    setDetailError(null);

    try {
      await requestJson<ArticleDetail>(`/api/v1/articles/${selectedArticleId}/resummarize`, {
        method: "POST"
      });
      setPipelineMode("resummarize");
      setResummarizeMessage("한국어 요약 작업을 시작했습니다.");
      await Promise.all([loadArticle(selectedArticleId), loadArticles(true)]);
    } catch (error) {
      setResummarizeMessage(
        error instanceof Error ? error.message : "요약 재생성 요청에 실패했습니다."
      );
    } finally {
      setResummarizeLoading(false);
    }
  };

  return (
    <main className="app-shell">
      <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-8">
        <header className="mb-6 rounded-2xl border border-white/40 bg-slate-900/90 p-6 text-slate-100 shadow-xl shadow-slate-900/25">
          <h1 className="font-display text-3xl font-semibold tracking-tight sm:text-4xl">
            InsightFlow
          </h1>
          <p className="mt-2 max-w-3xl text-sm text-slate-300 sm:text-base">
            URL을 수집하고, 추출 파이프라인 상태를 확인하고,
            요약과 검색 결과를 빠르게 검토하세요.
          </p>
        </header>

        <section className="grid gap-5 lg:grid-cols-[1.05fr_1fr]">
          <div className="space-y-5">
            <article className="panel">
              <div className="mb-4 flex items-center justify-between">
                <h2 className="panel-title">수집</h2>
              </div>
              <form className="space-y-3" onSubmit={handleIngest}>
                <input
                  value={ingestUrl}
                  onChange={(event) => setIngestUrl(event.target.value)}
                  placeholder="수집할 URL 입력 (예: https://example.com/article)"
                  className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm outline-none transition focus:border-slate-900"
                />
                <button
                  type="submit"
                  disabled={ingestLoading}
                  className="w-full rounded-xl bg-slate-900 px-4 py-2 text-sm font-medium text-white transition hover:bg-slate-700 disabled:cursor-not-allowed disabled:bg-slate-500"
                >
                  {ingestLoading ? "수집 중..." : "수집"}
                </button>
              </form>
              {ingestMessage && (
                <p className="mt-3 text-sm text-slate-700">
                  {ingestMessage}
                  {existingArticleId && (
                    <button
                      type="button"
                      onClick={() => setSelectedArticleId(existingArticleId)}
                      className="ml-2 font-medium text-sky-700 underline decoration-2 underline-offset-2"
                    >
                      상세 보기
                    </button>
                  )}
                </p>
              )}
            </article>

            <article className="panel">
              <div className="mb-4 flex items-center justify-between">
                <h2 className="panel-title">아티클</h2>
                <button
                  type="button"
                  onClick={() => void loadArticles()}
                  className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
                >
                  새로고침
                </button>
              </div>

              {articlesError && <p className="text-sm text-rose-700">{articlesError}</p>}
              {articlesLoading && articles.length === 0 && (
                <p className="text-sm text-slate-600">불러오는 중...</p>
              )}

              <div className="space-y-2">
                {articles.map((article) => (
                  <div
                    key={article.id}
                    className={`w-full rounded-xl border p-3 text-left transition hover:border-slate-500 hover:bg-slate-50 ${
                      selectedArticleId === article.id
                        ? "border-slate-900 bg-slate-50"
                        : "border-slate-200 bg-white"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => setSelectedArticleId(article.id)}
                      className="w-full text-left"
                    >
                      <div className="flex items-center justify-between gap-3">
                        <p className="truncate text-sm font-medium text-slate-800">{article.url}</p>
                        <span
                          className={`rounded-full px-2 py-1 text-[11px] font-semibold uppercase tracking-wide ${statusBadgeClasses[article.status]}`}
                        >
                          {statusLabels[article.status]}
                        </span>
                      </div>
                      {article.tldr && (
                        <p className="mt-2 line-clamp-2 text-xs text-slate-600">{article.tldr}</p>
                      )}
                      <p className="mt-2 text-[11px] text-slate-500">
                        업데이트 {formatDate(article.updated_at)}
                      </p>
                    </button>
                    <div className="mt-3 flex justify-end">
                      <button
                        type="button"
                        onClick={() => void handleDeleteArticle(article.id)}
                        disabled={deletingArticleId === article.id}
                        className="rounded-lg border border-rose-300 px-3 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-50 disabled:cursor-not-allowed disabled:text-rose-300"
                      >
                        {deletingArticleId === article.id ? "삭제 중..." : "삭제"}
                      </button>
                    </div>
                  </div>
                ))}
                {!articlesLoading && articles.length === 0 && (
                  <p className="text-sm text-slate-500">
                    아직 등록된 아티클이 없습니다.
                  </p>
                )}
              </div>
            </article>

            <article className="panel">
              <div className="mb-4 flex items-center justify-between">
                <h2 className="panel-title">검색</h2>
              </div>

              <form className="space-y-3" onSubmit={handleSearch}>
                <input
                  value={searchQuery}
                  onChange={(event) => setSearchQuery(event.target.value)}
                  placeholder="검색어 입력"
                  className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm outline-none transition focus:border-slate-900"
                />
                <div className="flex gap-2">
                  {(Object.keys(modeLabels) as SearchMode[]).map((mode) => (
                    <button
                      key={mode}
                      type="button"
                      onClick={() => setSearchMode(mode)}
                      className={`rounded-full px-3 py-1.5 text-xs font-medium transition ${
                        searchMode === mode
                          ? "bg-slate-900 text-white"
                          : "border border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
                      }`}
                    >
                      {modeLabels[mode]}
                    </button>
                  ))}
                </div>
                <button
                  type="submit"
                  disabled={searchLoading}
                  className="w-full rounded-xl bg-sky-700 px-4 py-2 text-sm font-medium text-white transition hover:bg-sky-600 disabled:cursor-not-allowed disabled:bg-sky-400"
                >
                  {searchLoading ? "검색 중..." : "검색"}
                </button>
              </form>

              {searchError && <p className="mt-3 text-sm text-rose-700">{searchError}</p>}

              <div className="mt-4 space-y-2">
                {searchResults.map((result) => (
                  <button
                    key={`${result.id}-${result.score}`}
                    type="button"
                    onClick={() => setSelectedArticleId(result.id)}
                    className="w-full rounded-xl border border-slate-200 bg-white p-3 text-left hover:border-slate-500 hover:bg-slate-50"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <p className="truncate text-sm font-medium text-slate-800">{result.url}</p>
                      <span className="text-xs font-semibold text-slate-600">
                        {result.score.toFixed(4)}
                      </span>
                    </div>
                    {result.tldr && (
                      <p className="mt-1 line-clamp-2 text-xs text-slate-600">{result.tldr}</p>
                    )}
                  </button>
                ))}
                {!searchLoading && searchResults.length === 0 && (
                  <p className="text-sm text-slate-500">검색 결과가 없습니다.</p>
                )}
              </div>
            </article>
          </div>

          <article className="panel lg:min-h-[680px]">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="panel-title">상세</h2>
              {selectedArticle && (
                <span
                  className={`rounded-full px-2 py-1 text-[11px] font-semibold uppercase tracking-wide ${statusBadgeClasses[selectedArticle.status]}`}
                >
                  {statusLabels[selectedArticle.status]}
                </span>
              )}
            </div>

            {!selectedArticleId && (
              <p className="text-sm text-slate-500">
                아티클을 선택하면 상세 정보가 표시됩니다.
              </p>
            )}
            {detailLoading && !selectedArticle && (
              <p className="text-sm text-slate-500">
                상세 정보를 불러오는 중...
              </p>
            )}
            {detailError && <p className="text-sm text-rose-700">{detailError}</p>}

            {selectedArticle && (
              <div className="space-y-5">
                <div className="space-y-2">
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">URL</p>
                  <a
                    href={selectedArticle.url}
                    target="_blank"
                    rel="noreferrer"
                    className="break-all text-sm font-medium text-sky-700 underline decoration-2 underline-offset-2"
                  >
                    {selectedArticle.url}
                  </a>
                  <p className="text-xs text-slate-500">
                    생성 {formatDate(selectedArticle.created_at)} | 업데이트{" "}
                    {formatDate(selectedArticle.updated_at)}
                  </p>
                  <div className="pt-1">
                    <button
                      type="button"
                      onClick={() => void handleResummarize()}
                      disabled={resummarizeLoading || pipelineMode === "resummarize"}
                      className="rounded-lg border border-sky-300 px-3 py-1.5 text-xs font-medium text-sky-700 hover:bg-sky-50 disabled:cursor-not-allowed disabled:text-sky-300"
                    >
                      {resummarizeLoading || pipelineMode === "resummarize"
                        ? "요약 재생성 중..."
                        : "한국어로 다시 요약"}
                    </button>
                  </div>
                  {pipelineMode === "resummarize" && (
                    <p className="text-xs text-slate-600">
                      진행 상태: {statusLabels[selectedArticle.status]}
                    </p>
                  )}
                  {resummarizeMessage && <p className="text-xs text-slate-600">{resummarizeMessage}</p>}
                </div>

                {selectedArticle.status === "failed" && selectedArticle.last_error && (
                  <div className="rounded-xl border border-rose-300 bg-rose-50 p-3">
                    <p className="text-xs font-semibold uppercase tracking-wide text-rose-700">
                      마지막 오류
                    </p>
                    <p className="mt-1 text-sm text-rose-800">{selectedArticle.last_error}</p>
                  </div>
                )}

                <section>
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">TLDR</p>
                  <p className="mt-2 text-sm text-slate-800">
                    {selectedArticle.tldr ||
                      summary?.tldr ||
                      "아직 요약이 생성되지 않았습니다."}
                  </p>
                </section>

                <section>
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    Key Points(핵심 포인트)
                  </p>
                  {keyPoints.length > 0 ? (
                    <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-800">
                      {keyPoints.map((point) => (
                        <li key={point}>{point}</li>
                      ))}
                    </ul>
                  ) : (
                    <p className="mt-2 text-sm text-slate-500">
                      핵심 포인트가 없습니다.
                    </p>
                  )}
                </section>

                <section>
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    Takeaways(학습 포인트)
                  </p>
                  {takeaways.length > 0 ? (
                    <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-800">
                      {takeaways.map((takeaway) => (
                        <li key={takeaway}>{takeaway}</li>
                      ))}
                    </ul>
                  ) : (
                    <p className="mt-2 text-sm text-slate-500">
                      학습 포인트가 없습니다.
                    </p>
                  )}
                </section>

                <section>
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    Glossary(용어집)
                  </p>
                  {glossary.length > 0 ? (
                    <div className="mt-2 space-y-2">
                      {glossary.map((item) => (
                        <div
                          key={`${item.term}-${item.definition}`}
                          className="rounded-lg border border-slate-200 bg-white p-2"
                        >
                          <p className="text-sm font-semibold text-slate-800">{item.term}</p>
                          <p className="text-sm text-slate-700">{item.definition}</p>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="mt-2 text-sm text-slate-500">
                      용어집 항목이 없습니다.
                    </p>
                  )}
                </section>
              </div>
            )}
          </article>
        </section>
      </div>
    </main>
  );
}

