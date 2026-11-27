"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import BackendStatus from "./backend-status";
import demoCases from "./demo-cases.json";
import { copy, formatEuro, prepareRequest, quoteLanguage } from "./review-copy";

const RULES_KEY = "fine-print-personal-rules";
const LANGUAGE_KEY = "fine-print-interface-language";
const PREFERENCES_CHANGED = "fine-print-preferences-changed";
const DEFAULT_RULES = { noRecurring: true, useCap: false, monthlyCap: "5" };
const DEFAULT_SNAPSHOT = JSON.stringify(DEFAULT_RULES);
const TEXT_LIMIT = 20000;
const SOURCES = ["advertisement", "terms"];
const temporaryPreferences = new Map();

function subscribeToPreferences(callback) {
  window.addEventListener("storage", callback);
  window.addEventListener(PREFERENCES_CHANGED, callback);
  return () => {
    window.removeEventListener("storage", callback);
    window.removeEventListener(PREFERENCES_CHANGED, callback);
  };
}

function browserPreference(key, fallback) {
  if (temporaryPreferences.has(key)) return temporaryPreferences.get(key);
  try {
    return window.localStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
}

function savePreference(key, value) {
  try {
    window.localStorage.setItem(key, value);
    temporaryPreferences.delete(key);
  } catch {
    temporaryPreferences.set(key, value);
  }
  window.dispatchEvent(new Event(PREFERENCES_CHANGED));
}

function readRuleSnapshot() {
  return browserPreference(RULES_KEY, DEFAULT_SNAPSHOT);
}

function readLanguage() {
  return browserPreference(LANGUAGE_KEY, "en") === "bg" ? "bg" : "en";
}

function readServerRules() {
  return DEFAULT_SNAPSHOT;
}

function readServerLanguage() {
  return "en";
}

function readRules(snapshot) {
  try {
    const saved = JSON.parse(snapshot);
    return {
      noRecurring: typeof saved.noRecurring === "boolean" ? saved.noRecurring : DEFAULT_RULES.noRecurring,
      useCap: typeof saved.useCap === "boolean" ? saved.useCap : DEFAULT_RULES.useCap,
      monthlyCap: typeof saved.monthlyCap === "string" ? saved.monthlyCap : DEFAULT_RULES.monthlyCap,
    };
  } catch {
    return DEFAULT_RULES;
  }
}

function SourceInput({ source, value, onChange, inputRef, example, active, text }) {
  const reference = example?.[source];

  return (
    <div className={"source-input" + (active ? " source-active" : "")}>
      <div className="source-input-header">
        <label htmlFor={source}>{text.sourceName[source]}</label>
        {reference && (
          <a href={reference.url} target="_blank" rel="noreferrer" className="source-link">
            {text.viewSource}<span aria-hidden="true"> ↗</span>
          </a>
        )}
      </div>
      <textarea
        ref={inputRef}
        id={source}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        maxLength={TEXT_LIMIT}
        placeholder={text.placeholder[source]}
        rows={6}
      />
    </div>
  );
}

function Finding({ review, text, language, onEvidence, activeEvidence, headingRef }) {
  const comparison = review.comparison;
  const priceVisible = comparison.kind !== "insufficient_evidence" &&
    comparison.reason !== "automatic_end" && comparison.terms_monthly_eur != null;

  return (
    <section className={"finding finding-" + comparison.kind} aria-labelledby="finding-title">
      <div className="finding-header">
        <div>
          <p className="section-label">{text.findings}</p>
          <h2 id="finding-title" ref={headingRef} tabIndex={-1}>{text.kinds[comparison.kind]}</h2>
          <p className="finding-reason">{text.reasons[comparison.reason]}</p>
        </div>
        {priceVisible && (
          <dl className="prices">
            {comparison.kind === "contradiction" && comparison.advertised_monthly_eur != null && (
              <div>
                <dt>{text.advertisedPrice}</dt>
                <dd>{formatEuro(comparison.advertised_monthly_eur, language)}</dd>
              </div>
            )}
            <div>
              <dt>{text.termsPrice}</dt>
              <dd>{formatEuro(comparison.terms_monthly_eur, language)}</dd>
            </div>
          </dl>
        )}
      </div>

      <div className="evidence-grid">
        {SOURCES.map((source) => (
          <section key={source} className="evidence-column">
            <h3>{text.sourceTitle[source]}</h3>
            {comparison[source].length === 0 && <p>{text.noExcerpt}</p>}
            {comparison[source].map((item) => {
              const key = item.source + ":" + item.start;
              return (
                <button
                  key={key}
                  type="button"
                  className={"quote-button" + (activeEvidence === key ? " quote-active" : "")}
                  onClick={() => onEvidence(item)}
                >
                  <q lang={quoteLanguage(item.quote)}>{item.quote}</q>
                  <span>{text.highlight} <i aria-hidden="true">↗</i></span>
                </button>
              );
            })}
          </section>
        ))}
      </div>

      {review.results.length > 0 && (
        <section className="rule-results" aria-labelledby="rule-results-title">
          <h3 id="rule-results-title">{text.checks}</h3>
          <ul>
            {review.results.map((result) => (
              <li key={result.type} className={"rule-result-" + result.status}>
                <span>
                  {result.type === "no_recurring_charge" ? text.noRecurring : text.useCap}
                  {result.type === "monthly_price_cap" && " · " + formatEuro(result.limit_eur, language)}
                </span>
                <strong>{text.statuses[result.status]}</strong>
              </li>
            ))}
          </ul>
        </section>
      )}
    </section>
  );
}

export default function ReverseTest() {
  const ruleSnapshot = useSyncExternalStore(subscribeToPreferences, readRuleSnapshot, readServerRules);
  const language = useSyncExternalStore(subscribeToPreferences, readLanguage, readServerLanguage);
  const rules = readRules(ruleSnapshot);
  const text = copy[language];
  const [advertisement, setAdvertisement] = useState("");
  const [terms, setTerms] = useState("");
  const [example, setExample] = useState(null);
  const [review, setReview] = useState(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState(null);
  const [activeEvidence, setActiveEvidence] = useState(null);
  const [requestOpen, setRequestOpen] = useState(false);
  const [requestEdit, setRequestEdit] = useState(null);
  const [copyStatus, setCopyStatus] = useState(null);
  const adInput = useRef(null);
  const termsInput = useRef(null);
  const rulesPanel = useRef(null);
  const capInput = useRef(null);
  const findingHeading = useRef(null);
  const activeRequest = useRef(null);
  const requestInput = useRef(null);

  useEffect(() => {
    document.documentElement.lang = language;
  }, [language]);

  useEffect(() => {
    if (review) findingHeading.current?.focus();
  }, [review]);

  useEffect(() => {
    if (requestOpen) requestInput.current?.focus();
  }, [requestOpen]);

  function clearReview() {
    activeRequest.current?.abort();
    activeRequest.current = null;
    setReview(null);
    setPending(false);
    setError(null);
    setActiveEvidence(null);
    setRequestOpen(false);
    setRequestEdit(null);
    setCopyStatus(null);
  }

  function changeRule(key, value) {
    clearReview();
    savePreference(RULES_KEY, JSON.stringify({ ...rules, [key]: value }));
  }

  function changeSource(setValue, value) {
    clearReview();
    setExample(null);
    setValue(value);
  }

  function loadExample(next) {
    clearReview();
    setExample(next);
    setAdvertisement(next.advertisement.text);
    setTerms(next.terms.text);
    adInput.current?.focus();
  }

  function showEvidence(item) {
    const field = item.source === "advertisement" ? adInput.current : termsInput.current;
    if (!field || field.value.slice(item.start, item.end) !== item.quote) return;
    setActiveEvidence(item.source + ":" + item.start);
    field.focus({ preventScroll: true });
    field.setSelectionRange(item.start, item.end);
    field.scrollIntoView({ block: "nearest" });
  }

  async function runTest(event) {
    event.preventDefault();
    clearReview();
    const selected = [];
    if (rules.noRecurring) selected.push({ type: "no_recurring_charge" });
    if (rules.useCap) {
      const cap = rules.monthlyCap.trim().replace(",", ".");
      if (!/^\d{1,5}(?:\.\d{1,2})?$/.test(cap) || Number(cap) > 10000) {
        setError("invalidCap");
        if (rulesPanel.current) rulesPanel.current.open = true;
        capInput.current?.focus();
        return;
      }
      selected.push({ type: "monthly_price_cap", max_monthly_eur: cap });
    }
    if (!advertisement.trim() && !terms.trim()) {
      setError("emptyInputs");
      adInput.current?.focus();
      return;
    }

    const controller = new AbortController();
    activeRequest.current = controller;
    setPending(true);
    const timeout = window.setTimeout(() => controller.abort(), 8000);

    try {
      const response = await fetch("/api/reverse-test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          advertisement,
          terms,
          rules: selected,
          offer_context: example?.context ?? "",
        }),
        signal: controller.signal,
      });
      if (!response.ok) throw new Error("Reverse Test request failed");
      const result = await response.json();
      if (activeRequest.current !== controller) return;
      if (!result.comparison?.kind) {
        setError("restartBackend");
        return;
      }
      setReview(result);
    } catch {
      if (activeRequest.current === controller) setError("requestFailed");
    } finally {
      window.clearTimeout(timeout);
      if (activeRequest.current === controller) {
        activeRequest.current = null;
        setPending(false);
      }
    }
  }

  const draft = requestEdit ?? (requestOpen && review ? prepareRequest(review.comparison, example, language) : "");
  async function copyRequest() {
    try {
      await navigator.clipboard.writeText(draft);
      setCopyStatus("copied");
    } catch {
      requestInput.current?.focus();
      requestInput.current?.select();
      setCopyStatus("copyManually");
    }
  }

  return (
    <>
      <header className="masthead">
        <div className="masthead-inner">
          <a className="wordmark" href="#review">Fine Print<span aria-hidden="true">.</span></a>
          <div className="header-tools">
            <BackendStatus labels={{ checking: text.checking, connected: text.local, unavailable: text.offline }} />
            <div className="language-switch" role="group" aria-label={text.language}>
              <button type="button" lang="en" aria-label="English" aria-pressed={language === "en"} onClick={() => savePreference(LANGUAGE_KEY, "en")}>EN</button>
              <button type="button" lang="bg" aria-label="Български" aria-pressed={language === "bg"} onClick={() => savePreference(LANGUAGE_KEY, "bg")}>BG</button>
            </div>
          </div>
        </div>
      </header>

      <main id="review" className="review-sheet">
        <div className="review-intro">
          <h1>{text.title}</h1>
          <p>{text.intro}</p>
        </div>

        <form className="review-form" onSubmit={runTest} noValidate>
          <div className="source-grid">
            <SourceInput source="advertisement" value={advertisement} onChange={(value) => changeSource(setAdvertisement, value)}
              inputRef={adInput} example={example} active={activeEvidence?.startsWith("advertisement:")} text={text} />
            <SourceInput source="terms" value={terms} onChange={(value) => changeSource(setTerms, value)}
              inputRef={termsInput} example={example} active={activeEvidence?.startsWith("terms:")} text={text} />
          </div>
          <div className="source-meta">
            <p>{example ? example.context + " · " + (example.id === "uchase" ? text.archived : text.checked) : text.scope}</p>
            <div className="examples" role="group" aria-label={text.examples}>
              <span>{text.examples}</span>
              {demoCases.map((item) => (
                <button key={item.id} type="button" aria-pressed={example?.id === item.id} onClick={() => loadExample(item)}>
                  {text.exampleName[item.id]}
                </button>
              ))}
            </div>
          </div>

          <div className="review-actions">
            <details className="personal-rules" ref={rulesPanel}>
              <summary>
                <strong>{text.personalRules}</strong>
                <span>{text.selectedRules(Number(rules.noRecurring) + Number(rules.useCap))}</span>
              </summary>
              <div className="rule-inputs">
                <label><input type="checkbox" checked={rules.noRecurring} onChange={(event) => changeRule("noRecurring", event.target.checked)} /> {text.noRecurring}</label>
                <div className="cap-row">
                  <label><input type="checkbox" checked={rules.useCap} onChange={(event) => changeRule("useCap", event.target.checked)} /> {text.useCap}</label>
                  <label className="cap-field">
                    <input ref={capInput} type="text" inputMode="decimal" aria-label={text.capLabel}
                      aria-invalid={error === "invalidCap"} maxLength={8} value={rules.monthlyCap} disabled={!rules.useCap}
                      onChange={(event) => changeRule("monthlyCap", event.target.value)} />
                    <span>{text.currencyUnit}</span>
                  </label>
                </div>
              </div>
            </details>
            <button className="check-button" type="submit" disabled={pending}>
              {pending ? text.running : text.run}<span aria-hidden="true"> ↗</span>
            </button>
          </div>
          {error && <p className="review-error" role="alert">{text[error]}</p>}
        </form>

        <div className="review-output" aria-busy={pending}>
          {review && (
            <>
              <Finding review={review} text={text} language={language} onEvidence={showEvidence}
                activeEvidence={activeEvidence} headingRef={findingHeading} />
              <section className="next-step" aria-labelledby="request-title">
                <h2 id="request-title">{text.nextStep}</h2>
                {requestOpen ? (
                  <div className="request-editor">
                    <label htmlFor="follow-up">{text.draftLabel}</label>
                    <textarea id="follow-up" ref={requestInput} rows={7} value={draft} onChange={(event) => {
                      setRequestEdit(event.target.value);
                      setCopyStatus(null);
                    }} />
                    <div className="copy-actions">
                      <button className="text-button" type="button" disabled={!draft.trim()} onClick={copyRequest}>{text.copy}</button>
                      <p role="status">{copyStatus && text[copyStatus]}</p>
                    </div>
                  </div>
                ) : (
                  <button className="text-button" type="button" onClick={() => setRequestOpen(true)}>{text.prepare}</button>
                )}
              </section>
            </>
          )}
        </div>
      </main>
    </>
  );
}
