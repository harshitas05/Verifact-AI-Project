import { useEffect, useRef, useState } from "react";
import "./App.css";
import "./History.css";
import Navbar, { LoginModal } from "./components/Navbar";

const API_BASE = "http://127.0.0.1:8000";


// ------------------------------------------------------------
// Small helper functions
// ------------------------------------------------------------

function getStatusClass(status = "") {
  const value = status.toLowerCase();

  if (
    value.includes("contradicted") ||
    value.includes("hallucination") ||
    value.includes("weak")
  ) {
    return "status-warning";
  }

  if (value.includes("supported")) {
    return "status-supported";
  }

  return "status-uncertain";
}

// "INSUFFICIENT_EVIDENCE" -> "INSUFFICIENT EVIDENCE"
function formatStatus(status = "") {
  return status.replace(/_/g, " ");
}

function formatDate(iso = "") {
  const date = new Date(iso);

  if (Number.isNaN(date.getTime())) {
    return "";
  }

  return date.toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
}

function reliabilityColor(label = "") {
  if (label === "High") return "#16a34a";
  if (label === "Moderate") return "#d97706";
  return "#dc2626";
}


// ------------------------------------------------------------
// Circular reliability gauge
// ------------------------------------------------------------

function ReliabilityGauge({ score, label }) {
  const radius = 54;
  const circumference = 2 * Math.PI * radius;
  const value = Math.max(0, Math.min(100, Number(score) || 0));
  const offset = circumference * (1 - value / 100);
  const color = reliabilityColor(label);

  return (
    <div className="gauge">
      <svg
        viewBox="0 0 140 140"
        className="gauge-svg"
        role="img"
        aria-label={`Reliability ${Math.round(value)} percent, ${label}`}
      >
        <circle cx="70" cy="70" r={radius} className="gauge-track" />

        <circle
          cx="70"
          cy="70"
          r={radius}
          className="gauge-fill"
          style={{
            stroke: color,
            strokeDasharray: circumference,
            strokeDashoffset: offset,
          }}
          transform="rotate(-90 70 70)"
        />

        <text x="70" y="70" textAnchor="middle" className="gauge-value">
          {Math.round(value)}%
        </text>

        <text
          x="70"
          y="92"
          textAnchor="middle"
          className="gauge-label"
          style={{ fill: color }}
        >
          {label}
        </text>
      </svg>
    </div>
  );
}


// ------------------------------------------------------------
// Main app
// ------------------------------------------------------------

function App() {
  const [text, setText] = useState("");
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const [history, setHistory] = useState([]);
  const [stats, setStats] = useState(null);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [historyError, setHistoryError] = useState("");
  const [openingId, setOpeningId] = useState(null);
  const [user, setUser] = useState(null);
const [loginOpen, setLoginOpen] = useState(false);

  const resultsRef = useRef(null);

  const scrollToResults = () => {
    setTimeout(() => {
      resultsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    }, 100);
  };

  // ---------- history + stats ----------

  const loadHistory = async () => {
    setHistoryLoading(true);
    setHistoryError("");

    try {
      const [historyResponse, statsResponse] = await Promise.all([
        fetch(`${API_BASE}/history?limit=20`),
        fetch(`${API_BASE}/stats`),
      ]);

      if (!historyResponse.ok || !statsResponse.ok) {
        throw new Error("History request failed");
      }

      const historyData = await historyResponse.json();
      const statsData = await statsResponse.json();

      setHistory(historyData.items || []);
      setStats(statsData);
    } catch (err) {
      console.error(err);

      setHistoryError(
        "Could not load the history. Make sure the backend is running."
      );
    } finally {
      setHistoryLoading(false);
    }
  };

  useEffect(() => {
    loadHistory();
  }, []);

  // ---------- open an old verification ----------

  const openVerification = async (id) => {
    setOpeningId(id);
    setError("");

    try {
      const response = await fetch(`${API_BASE}/verification/${id}`);

      if (!response.ok) {
        throw new Error("Verification not found");
      }

      const data = await response.json();

      setResult(data);

      if (data.input_text) {
        setText(data.input_text);
      }

      scrollToResults();
    } catch (err) {
      console.error(err);
      setError("Could not open that verification.");
    } finally {
      setOpeningId(null);
    }
  };

  // ---------- run a new verification ----------

  const handleVerification = async () => {
    if (!text.trim()) {
      setError("Please enter some AI-generated text to verify.");
      return;
    }

    setLoading(true);
    setError("");
    setResult(null);

    try {
      const response = await fetch(`${API_BASE}/verify`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          text: text.trim(),
        }),
      });

      if (!response.ok) {
        throw new Error("Backend request failed");
      }

      const data = await response.json();

      if (!data.success) {
        setError(data.error || "Verification failed.");
        return;
      }

      setResult(data);
      scrollToResults();
      loadHistory();
    } catch (err) {
      console.error(err);

      setError(
        "Unable to connect to VeriFact AI backend. Make sure the FastAPI server is running."
      );
    } finally {
      setLoading(false);
    }
  };

  // ---------- numbers shown in the summary ----------

  const claimCounts = result
    ? result.claims.reduce((counts, claim) => {
        counts[claim.status] = (counts[claim.status] || 0) + 1;
        return counts;
      }, {})
    : {};

  return (
    <div className="app">
      <Navbar
  user={user}
  onLoginClick={() => setLoginOpen(true)}
  onLogout={() => setUser(null)}
/>

<LoginModal
  open={loginOpen}
  onClose={() => setLoginOpen(false)}
  onLogin={async (username, password) => {
    if (username === "demo" && password === "demo123") {
      setUser(username);
      setLoginOpen(false);
      return "";
    }

    return "Invalid username or password.";
  }}
/>

      {/* HERO */}
      <section className="hero">
        <div className="hero-content">

          <div className="hero-badge">
            ✦ AI-POWERED FACT VERIFICATION
          </div>

          <h1>
            Detect AI Hallucinations
            <br />
            with <span>VeriFact AI</span>
          </h1>

          <p>
            Verify AI-generated responses using claim extraction,
            semantic analysis, and evidence from multiple online sources.
          </p>

          <div className="hero-buttons">
            <button
              className="primary-btn"
              onClick={() =>
                document
                  .getElementById("verification-section")
                  ?.scrollIntoView({ behavior: "smooth" })
              }
            >
              Start Verification →
            </button>

            <button
              className="secondary-btn"
              onClick={() =>
                document
                  .getElementById("how-section")
                  ?.scrollIntoView({ behavior: "smooth" })
              }
            >
              How It Works
            </button>
          </div>

          <div className="hero-features">
            <div>
              <span>✓</span>
              Multi-source evidence
            </div>

            <div>
              <span>✓</span>
              NLP semantic analysis
            </div>

            <div>
              <span>✓</span>
              Claim-level verification
            </div>
          </div>
        </div>

        <div className="hero-visual">
          <div className="ai-orbit">
            <div className="orbit-ring ring-one"></div>
            <div className="orbit-ring ring-two"></div>

            <div className="ai-core">
              <div className="ai-icon">✦</div>
              <strong>AI</strong>
              <span>VERIFY</span>
            </div>

            <div className="floating-card card-top">
              <span>✓</span>
              Evidence
              <strong>Verified</strong>
            </div>

            <div className="floating-card card-bottom">
              <span>⌁</span>
              Semantic
              <strong>Analysis</strong>
            </div>
          </div>
        </div>
      </section>

      {/* VERIFICATION */}
      <section
        className="verification-section"
        id="verification-section"
      >
        <div className="section-heading">
          <div className="section-label">
            VERIFICATION ENGINE
          </div>

          <h2>
            Verify an AI-Generated Response
          </h2>

          <p>
            Paste an AI-generated response below. VeriFact AI
            extracts factual claims and compares them with
            evidence retrieved from online sources.
          </p>
        </div>

        <div className="verification-container">

          <div className="input-panel">

            <div className="panel-header">
              <div>
                <h3>AI-Generated Text</h3>
                <span>Enter the response you want to verify</span>
              </div>

              <span className="live-badge">
                ● LIVE
              </span>
            </div>

            <textarea
              value={text}
              onChange={(e) => {
                setText(e.target.value);
                setError("");
              }}
              placeholder="Example: The Eiffel Tower was completed in 1889 and is located in Paris, France..."
            />

            <div className="input-footer">
              <span>
                {text.length} characters
              </span>

              <button
                className="verify-btn"
                onClick={handleVerification}
                disabled={loading}
              >
                {loading ? (
                  <>
                    <span className="spinner"></span>
                    Verifying...
                  </>
                ) : (
                  <>
                    Verify Response →
                  </>
                )}
              </button>
            </div>

            {error && (
              <div className="error-message">
                ⚠ {error}
              </div>
            )}
          </div>

          {/* RESULT */}
          {result && (
            <div className="results-area" ref={resultsRef}>

              {/* SUMMARY */}
              <div className="result-header">

                <div>
                  <div className="section-label">
                    VERIFICATION COMPLETE
                  </div>

                  <h2>
                    Verification Results
                  </h2>
                </div>

                <div
                  className={`overall-status ${getStatusClass(
                    result.result
                  )}`}
                >
                  {formatStatus(result.result)}
                </div>
              </div>

              {/* GAUGE + CLAIM COUNTS */}
              <div className="summary-row">
                <ReliabilityGauge
                  score={result.reliability_score}
                  label={result.reliability_label}
                />

                <div className="summary-details">
                  <h3>Reliability of this response</h3>

                  <div className="claim-chips">
                    <span className="chip chip-supported">
                      ✓ {claimCounts.SUPPORTED || 0} supported
                    </span>

                    <span className="chip chip-contradicted">
                      ✕ {claimCounts.CONTRADICTED || 0} contradicted
                    </span>

                    <span className="chip chip-insufficient">
                      ? {claimCounts.INSUFFICIENT_EVIDENCE || 0} insufficient evidence
                    </span>
                  </div>

                  <p className="disclaimer">
                    This score shows how much of the response is backed
                    by the evidence we found. It is not a guarantee of
                    truth: the evidence comes from a limited set of
                    sources, and opinions, predictions or very specific
                    claims may need a human check. Insufficient evidence
                    does not mean a claim is false.
                  </p>
                </div>
              </div>

              {/* STATS */}
              <div className="stats-grid">

                <div className="stat-card">
                  <span className="stat-icon">◉</span>

                  <div>
                    <span>Claims Checked</span>
                    <strong>
                      {result.claims.length}
                    </strong>
                  </div>
                </div>

                <div className="stat-card">
                  <span className="stat-icon">◎</span>

                  <div>
                    <span>Sources Checked</span>
                    <strong>
                      {result.sources_checked}
                    </strong>
                  </div>
                </div>

                <div className="stat-card">
                  <span className="stat-icon">✓</span>

                  <div>
                    <span>Supporting Sources</span>
                    <strong>
                      {result.supporting_sources}
                    </strong>
                  </div>
                </div>

                <div className="stat-card">
                  <span className="stat-icon">◷</span>

                  <div>
                    <span>Verification Time</span>
                    <strong>
                      {(result.latency / 1000).toFixed(1)} s
                    </strong>
                  </div>
                </div>

              </div>

              {/* CLAIMS */}
              <div className="claims-wrapper">

                <div className="result-section-title">
                  <h3>Claim Analysis</h3>

                  <span>
                    {result.claims.length} claim
                    {result.claims.length !== 1
                      ? "s"
                      : ""}
                  </span>
                </div>

                {result.claims.map(
                  (claim, index) => (
                    <div
                      className="claim-card"
                      key={index}
                    >

                      <div className="claim-top">

                        <div className="claim-number">
                          {String(index + 1).padStart(
                            2,
                            "0"
                          )}
                        </div>

                        <div className="claim-content">

                          <div className="claim-label">
                            CLAIM
                          </div>

                          <p className="claim-text">
                            {claim.claim}
                          </p>

                          <div className="claim-meta">

                            <span
                              className={`claim-status ${getStatusClass(
                                claim.status
                              )}`}
                            >
                              {formatStatus(claim.status)}
                            </span>

                            <span>
                              Evidence similarity:{" "}
                              <strong>
                                {claim.confidence}%
                              </strong>
                            </span>

                            <span>
                              Sources:{" "}
                              <strong>
                                {claim.sources_checked}
                              </strong>
                            </span>

                            <span>
                              Agree / disagree:{" "}
                              <strong>
                                {claim.supporting_sources} /{" "}
                                {claim.contradicting_sources}
                              </strong>
                            </span>

                          </div>

                        </div>

                      </div>

                      {/* SOURCES */}
                      {claim.sources?.length > 0 && (
                        <div className="sources-area">

                          <div className="sources-heading">
                            <h4>
                              Evidence Sources
                            </h4>

                            <span>
                              {claim.sources.length}{" "}
                              source
                              {claim.sources.length !== 1
                                ? "s"
                                : ""}
                            </span>
                          </div>

                          <div className="sources-grid">

                            {claim.sources.map(
                              (source, sourceIndex) => (
                                <div
                                  className="source-card"
                                  key={sourceIndex}
                                >

                                  <div className="source-top">

                                    <div className="source-number">
                                      {sourceIndex + 1}
                                    </div>

                                    <div>
                                      <h5>
                                        {source.title ||
                                          source.source}
                                      </h5>

                                      <span className="source-domain">
                                        {source.domain ||
                                          source.source}
                                      </span>
                                    </div>

                                  </div>

                                  <div className="source-score">

                                    <span>
                                      Semantic Similarity
                                    </span>

                                    <strong>
                                      {source.similarity}%
                                    </strong>

                                  </div>

                                  <div
                                    className={`source-status ${getStatusClass(
                                      source.status
                                    )}`}
                                  >
                                    {formatStatus(source.status)}
                                  </div>

                                  {source.evidence_sentence && (
                                    <p className="evidence-sentence">
                                      “{source.evidence_sentence}”
                                    </p>
                                  )}

                                  <div className="source-meta">
                                    {source.nli_label && (
                                      <span className="source-nli">
                                        NLI: {source.nli_label}
                                        {source.nli_confidence != null &&
                                          ` (${Math.round(
                                            source.nli_confidence * 100
                                          )}%)`}
                                      </span>
                                    )}

                                    {source.year_conflict && (
                                      <span className="year-badge">
                                        Year mismatch
                                      </span>
                                    )}

                                    {source.relevant === false && (
                                      <span className="off-topic-badge">
                                        Off-topic · ignored
                                      </span>
                                    )}
                                  </div>

                                  <a
                                    href={source.url}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="source-link"
                                  >
                                    View Source ↗️
                                  </a>

                                </div>
                              )
                            )}

                          </div>
                        </div>
                      )}

                      {/* BEST EVIDENCE */}
                      {claim.best_match && (
                        <div className="best-evidence">

                          <div className="evidence-heading">
                            <span>BEST MATCHING EVIDENCE</span>

                            <strong>
                              {claim.best_match.similarity}%
                              similarity
                            </strong>
                          </div>

                          <p>
                            {claim.best_match.text}
                          </p>

                          <a
                            href={claim.best_match.url}
                            target="_blank"
                            rel="noopener noreferrer"
                          >
                            Read full source ↗️
                          </a>

                        </div>
                      )}

                    </div>
                  )
                )}

              </div>

            </div>
          )}
        </div>
      </section>

      {/* HISTORY */}
      <section className="history-section" id="history-section">

        <div className="section-heading">
          <div className="section-label">
            HISTORY
          </div>

          <h2>
            Past Verifications
          </h2>

          <p>
            Every verification is saved. Open one to see its full
            report again.
          </p>
        </div>

        <div className="history-container">

          {stats && stats.has_data && (
            <div className="history-stats">

              <div className="history-stat">
                <span>Total verifications</span>
                <strong>{stats.total_verifications}</strong>
              </div>

              <div className="history-stat">
                <span>Average reliability</span>
                <strong>{stats.average_reliability}%</strong>
              </div>

              <div className="history-stat">
                <span>Supported claims</span>
                <strong>{stats.status_percentages?.SUPPORTED ?? 0}%</strong>
              </div>

              <div className="history-stat">
                <span>Contradicted claims</span>
                <strong>{stats.status_percentages?.CONTRADICTED ?? 0}%</strong>
              </div>

              <div className="history-stat">
                <span>Insufficient evidence</span>
                <strong>
                  {stats.status_percentages?.INSUFFICIENT_EVIDENCE ?? 0}%
                </strong>
              </div>

            </div>
          )}

          <div className="history-toolbar">
            <h3>Recent verifications</h3>

            <button
              className="history-refresh-btn"
              onClick={loadHistory}
              disabled={historyLoading}
            >
              {historyLoading ? "Loading..." : "Refresh"}
            </button>
          </div>

          {historyError && (
            <div className="error-message">
              ⚠ {historyError}
            </div>
          )}

          {!historyError && !historyLoading && history.length === 0 && (
            <p className="history-empty">
              No verification data available yet.
            </p>
          )}

          {history.map((item) => (
            <div className="history-item" key={item.id}>

              <div className="history-main">
                <p className="history-preview">{item.preview}</p>

                <span className="history-date">
                  {formatDate(item.created_at)} · {item.claim_count} claim
                  {item.claim_count !== 1 ? "s" : ""}
                </span>
              </div>

              <div className="history-side">
                <span
                  className="history-score"
                  style={{ color: reliabilityColor(item.reliability_label) }}
                >
                  {Math.round(item.reliability_score)}% ·{" "}
                  {item.reliability_label}
                </span>

                <span
                  className={`claim-status ${getStatusClass(
                    item.overall_result
                  )}`}
                >
                  {formatStatus(item.overall_result)}
                </span>

                <button
                  className="history-view-btn"
                  onClick={() => openVerification(item.id)}
                  disabled={openingId === item.id}
                >
                  {openingId === item.id ? "Opening..." : "View"}
                </button>
              </div>

            </div>
          ))}

        </div>
      </section>

      {/* HOW IT WORKS */}
      <section className="how-section" id="how-section">

        <div className="section-heading">
          <div className="section-label">
            HOW IT WORKS
          </div>

          <h2>
            From AI Text to Verified Evidence
          </h2>
        </div>

        <div className="steps-grid">

          <div className="step-card">
            <span>01</span>
            <h3>Extract Claims</h3>
            <p>
              The system separates the submitted
              response into individual factual claims.
            </p>
          </div>

          <div className="step-card">
            <span>02</span>
            <h3>Retrieve Evidence</h3>
            <p>
              Wikipedia, Wikidata and the web are searched
              to find evidence for each claim.
            </p>
          </div>

          <div className="step-card">
            <span>03</span>
            <h3>Compare Meaning</h3>
            <p>
              Sentence similarity finds the most relevant
              evidence sentence, and an NLI model checks
              whether it agrees or disagrees with the claim.
            </p>
          </div>

          <div className="step-card">
            <span>04</span>
            <h3>Score and Report</h3>
            <p>
              Sources vote on each claim, and the claim
              results are combined into a reliability score.
            </p>
          </div>

        </div>
      </section>

      <footer className="footer">
        <div>
          <strong>VeriFact AI</strong>
          <span>
            AI-Powered Hallucination Detection &
            Fact Verification
          </span>
        </div>

        <span>
          Final Year Project • 2026
        </span>
      </footer>

    </div>
  );
}

export default App;
