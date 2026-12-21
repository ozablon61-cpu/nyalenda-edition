import React, { useEffect, useMemo, useRef, useState } from "react";

const BASE = import.meta.env.BASE_URL;

const DESK_ORDER = [
  { key: "kenya", label: "Kisumu & Kenya" },
  { key: "africa_world", label: "Africa & World" },
  { key: "medicine", label: "Medicine" },
  { key: "science_earth", label: "Science & Earth" },
  { key: "tech_craft", label: "Tech & Craft" },
  { key: "film_tv", label: "Film & TV" },
  { key: "music", label: "Music" },
  { key: "style_photo", label: "Style & Photo" },
  { key: "books_ideas", label: "Books & Ideas" },
];

const TABS = [
  { id: "home", label: "Front" },
  ...DESK_ORDER.map((d) => ({ id: d.key, label: d.label })),
  { id: "wire", label: "Complete Wire" },
  { id: "back", label: "Back Page" },
];

const SUDOKU_BASE = [
  [1, 2, 3, 4, 5, 6],
  [4, 5, 6, 1, 2, 3],
  [2, 3, 1, 5, 6, 4],
  [5, 6, 4, 2, 3, 1],
  [3, 1, 2, 6, 4, 5],
  [6, 4, 5, 3, 1, 2],
];

const SUDOKU_MASK = [
  [1, 0, 0, 1, 0, 1],
  [0, 1, 0, 0, 1, 0],
  [1, 0, 1, 0, 0, 1],
  [0, 1, 0, 1, 0, 0],
  [1, 0, 0, 0, 1, 0],
  [0, 0, 1, 1, 0, 1],
];

function safeReadStorage(key, fallback) {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch {
    return fallback;
  }
}

function safeWriteStorage(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // ignore storage limits
  }
}

function getParagraphs(story) {
  if (!story) return [];
  if (Array.isArray(story.paragraphs) && story.paragraphs.length > 0) {
    return story.paragraphs;
  }
  return story.summary ? [story.summary] : [];
}

// Gracefully adapts older v1/v2 archived editions into the v3 desk structure
function normalizeEdition(raw) {
  if (!raw) return null;
  if (raw.schema_version === 3 && raw.desks) return raw;

  const desks = {
    kenya: {
      key: "kenya",
      label: "Kisumu & Kenya",
      subtitle: "Archived edition",
      featured: raw.kenya_local || [],
      wire: [],
    },
    africa_world: {
      key: "africa_world",
      label: "Africa & World",
      subtitle: "Archived edition",
      featured: raw.africa_world || [],
      wire: [],
    },
    medicine: {
      key: "medicine",
      label: "Medicine",
      subtitle: "Archived edition",
      featured: raw.medicine || [],
      wire: [],
    },
    books_ideas: {
      key: "books_ideas",
      label: "Books & Ideas",
      subtitle: "Archived pullout / culture",
      featured: [...(raw.pullout?.items || []), ...(raw.culture_craft || [])],
      wire: [],
    },
  };

  return {
    ...raw,
    meta: {
      ...raw.meta,
      total_features:
        (raw.lead ? 1 : 0) +
        Object.values(desks).reduce((acc, d) => acc + (d.featured?.length || 0), 0),
      total_wire: 0,
      desk_count: Object.keys(desks).length,
    },
    rapid_briefs: raw.rapid_briefs || [],
    desks,
    fun_wire: [],
  };
}

function NewsPhoto({ src, alt, credit, tag, lead = false }) {
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setFailed(false);
  }, [src]);

  return (
    <figure className="photo-wrap">
      <div className={`photo-frame ${lead ? "lead" : ""}`}>
        {src && !failed ? (
          <img
            src={src}
            alt={alt}
            loading="lazy"
            decoding="async"
            referrerPolicy="no-referrer"
            onError={() => setFailed(true)}
          />
        ) : (
          <div className="photo-fallback">
            <strong>{tag || "THE NYALENDA EDITION"}</strong>
            <span>No photo supplied</span>
          </div>
        )}
      </div>
      {credit && !failed && src && (
        <figcaption className="photo-credit">Photo: {credit}</figcaption>
      )}
    </figure>
  );
}

function WireRow({ item, isClipped, onClip, showDesk }) {
  const [hideImg, setHideImg] = useState(false);

  useEffect(() => {
    setHideImg(false);
  }, [item.image_url]);

  return (
    <div className="wire-row">
      {item.image_url && !hideImg && (
        <img
          className="wire-thumb"
          src={item.image_url}
          alt=""
          loading="lazy"
          decoding="async"
          referrerPolicy="no-referrer"
          onError={() => setHideImg(true)}
        />
      )}
      <div className="wire-content">
        <a
          className="wire-title"
          href={item.url}
          target="_blank"
          rel="noopener noreferrer"
        >
          {item.title}
        </a>
        {item.snippet && <p className="wire-snippet">{item.snippet}</p>}
        <div className="wire-meta">
          <span>
            {showDesk && (
              <strong style={{ color: "var(--accent)", marginRight: 5 }}>
                {item.beat || item.desk}
              </strong>
            )}
            <strong>{item.source_name}</strong> · {item.published}
          </span>
          <div className="mini-actions">
            <button
              className={`link-btn ${isClipped ? "clipped" : ""}`}
              style={{ padding: "2px 7px", fontSize: 10.5 }}
              onClick={() =>
                onClip({
                  headline: item.title,
                  summary: item.snippet || item.beat || "",
                  source_name: item.source_name,
                  url: item.url,
                  published: item.published,
                })
              }
            >
              {isClipped ? "Saved" : "Clip"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

function ArticleCard({ story, isClipped, onClip, onOpen, lead = false, full = true }) {
  if (!story) return null;
  const paragraphs = getParagraphs(story);
  const shown = full ? paragraphs : paragraphs.slice(0, 2);

  return (
    <article className="article-block">
      <NewsPhoto
        src={story.image_url}
        alt={story.image_alt || story.headline}
        credit={story.image_credit}
        tag={story.tag || story.source_name}
        lead={lead}
      />
      <div className="tag-row">
        <span className="tag">{story.tag || story.source_name}</span>
        {story.read_time_min ? (
          <span className="read-meta">
            {story.read_time_min} min read
            {story.word_count ? ` · ${story.word_count} words` : ""}
          </span>
        ) : null}
      </div>
      <h3
        className={`story-title ${lead ? "lead-title" : ""}`}
        onClick={() => onOpen(story)}
      >
        {story.headline}
      </h3>
      {story.subhead && <p className="subhead">{story.subhead}</p>}
      <div className={`article-body ${lead ? "lead-copy" : ""}`}>
        {shown.map((p, idx) => (
          <p key={idx}>{p}</p>
        ))}
      </div>
      {full && story.pull_quote && (
        <blockquote className="pull-quote">“{story.pull_quote}”</blockquote>
      )}
      <div className="story-footer">
        <span>
          <strong>{story.source_name}</strong> · {story.published}
        </span>
        <div className="mini-actions">
          <button
            className="link-btn"
            onClick={() => onOpen(story)}
          >
            Focus view
          </button>
          <button
            className={`link-btn ${isClipped ? "clipped" : ""}`}
            onClick={() => onClip(story)}
          >
            {isClipped ? "Saved" : "Clip"}
          </button>
          <a
            className="link-btn"
            href={story.url}
            target="_blank"
            rel="noopener noreferrer"
          >
            Source ↗
          </a>
        </div>
      </div>
    </article>
  );
}

function MiniSudoku({ seed = 0 }) {
  const solution = useMemo(
    () => SUDOKU_BASE.map((row) => row.map((v) => ((v - 1 + seed) % 6) + 1)),
    [seed]
  );

  const [values, setValues] = useState(() =>
    solution.map((row, r) => row.map((v, c) => (SUDOKU_MASK[r][c] ? String(v) : "")))
  );
  const [checked, setChecked] = useState(false);

  useEffect(() => {
    setValues(
      solution.map((row, r) =>
        row.map((v, c) => (SUDOKU_MASK[r][c] ? String(v) : ""))
      )
    );
    setChecked(false);
  }, [solution]);

  const updateCell = (r, c, raw) => {
    const clean = raw.replace(/[^1-6]/g, "").slice(-1);
    setChecked(false);
    setValues((prev) =>
      prev.map((row, ri) =>
        ri === r ? row.map((cell, ci) => (ci === c ? clean : cell)) : row
      )
    );
  };

  const reset = () => {
    setValues(
      solution.map((row, r) =>
        row.map((v, c) => (SUDOKU_MASK[r][c] ? String(v) : ""))
      )
    );
    setChecked(false);
  };

  const reveal = () => {
    setValues(solution.map((row) => row.map(String)));
    setChecked(true);
  };

  const allSolved = values.every((row, r) =>
    row.every((v, c) => Number(v) === solution[r][c])
  );

  return (
    <div>
      <div className="sudoku-grid" aria-label="6 by 6 quick Sudoku">
        {values.map((row, r) =>
          row.map((val, c) => {
            const given = Boolean(SUDOKU_MASK[r][c]);
            const rightBorder = c === 2 ? "box-right" : "";
            const bottomBorder = r === 1 || r === 3 ? "box-bottom" : "";
            const status =
              checked && !given && val
                ? Number(val) === solution[r][c]
                  ? "ok"
                  : "wrong"
                : "";
            return (
              <input
                key={`${r}-${c}`}
                className={`sudoku-cell ${given ? "given" : ""} ${rightBorder} ${bottomBorder} ${status}`}
                value={val}
                readOnly={given}
                inputMode="numeric"
                maxLength={1}
                aria-label={`Row ${r + 1} Column ${c + 1}`}
                onChange={(e) => updateCell(r, c, e.target.value)}
              />
            );
          })
        )}
      </div>
      <div className="mini-actions">
        <button className="link-btn" onClick={() => setChecked(true)}>
          Check
        </button>
        <button className="link-btn" onClick={reveal}>
          Solve
        </button>
        <button className="link-btn" onClick={reset}>
          Reset
        </button>
      </div>
      {checked && (
        <p style={{ fontSize: "0.85rem", marginTop: 6, fontFamily: "Inter, sans-serif" }}>
          {allSolved
            ? "Solved cleanly — close the paper and rest."
            : "Red squares clash with today's grid."}
        </p>
      )}
    </div>
  );
}

export default function App() {
  const [edition, setEdition] = useState(null);
  const [archive, setArchive] = useState([]);
  const [selectedFile, setSelectedFile] = useState("data/latest.json");
  const [tab, setTab] = useState("home");
  const [wireFilter, setWireFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [theme, setTheme] = useState(() => safeReadStorage("nyalenda-theme", "light"));
  const [fontScale, setFontScale] = useState(() => safeReadStorage("nyalenda-scale", 1));
  const [clippings, setClippings] = useState(() => safeReadStorage("nyalenda-clips", []));
  const [activeStory, setActiveStory] = useState(null);
  const [showClips, setShowClips] = useState(false);
  const [search, setSearch] = useState("");
  const [speaking, setSpeaking] = useState(false);
  const [quizPicks, setQuizPicks] = useState({});
  const searchRef = useRef(null);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    safeWriteStorage("nyalenda-theme", theme);
  }, [theme]);

  useEffect(() => {
    safeWriteStorage("nyalenda-scale", fontScale);
  }, [fontScale]);

  useEffect(() => {
    safeWriteStorage("nyalenda-clips", clippings);
  }, [clippings]);

  useEffect(() => {
    fetch(`${BASE}data/index.json`)
      .then((r) => (r.ok ? r.json() : []))
      .then((list) => setArchive(Array.isArray(list) ? list : []))
      .catch(() => setArchive([]));
  }, []);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    fetch(`${BASE}${selectedFile}`, { cache: "no-store" })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .then((data) => {
        if (!active) return;
        setEdition(normalizeEdition(data));
        setQuizPicks({});
        setTab("home");
        setWireFilter("all");
        setLoading(false);
      })
      .catch((err) => {
        if (!active) return;
        setError(`Could not load edition (${err.message}).`);
        setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedFile]);

  useEffect(() => {
    const onKey = (e) => {
      const tagName = document.activeElement?.tagName;
      if (e.key === "Escape") {
        setActiveStory(null);
        setShowClips(false);
        return;
      }
      if (tagName === "INPUT" || tagName === "TEXTAREA" || tagName === "SELECT") return;
      if (e.key === "/") {
        e.preventDefault();
        searchRef.current?.focus();
      } else if ((e.key === "ArrowRight" || e.key === "ArrowLeft") && !activeStory && !showClips) {
        const idx = TABS.findIndex((t) => t.id === tab);
        if (idx === -1) return;
        const next = e.key === "ArrowRight" ? Math.min(TABS.length - 1, idx + 1) : Math.max(0, idx - 1);
        setTab(TABS[next].id);
        window.scrollTo({ top: 0, behavior: "smooth" });
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [tab, activeStory, showClips]);

  useEffect(() => {
    return () => {
      if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    };
  }, []);

  const allFeatures = useMemo(() => {
    if (!edition) return [];
    const list = edition.lead ? [edition.lead] : [];
    for (const d of DESK_ORDER) {
      const items = edition.desks?.[d.key]?.featured || [];
      list.push(...items);
    }
    return list;
  }, [edition]);

  const allWire = useMemo(() => {
    if (!edition) return [];
    const list = [];
    for (const d of DESK_ORDER) {
      const items = edition.desks?.[d.key]?.wire || [];
      list.push(...items);
    }
    if (Array.isArray(edition.fun_wire)) list.push(...edition.fun_wire);
    return list.sort((a, b) => (b.ts || 0) - (a.ts || 0));
  }, [edition]);

  const filteredMasterWire = useMemo(() => {
    if (wireFilter === "all") return allWire;
    return allWire.filter((w) => w.desk === wireFilter);
  }, [allWire, wireFilter]);

  const searchHits = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return { features: [], wire: [] };
    const features = allFeatures.filter((s) =>
      [s.headline, s.subhead, s.summary, ...getParagraphs(s), s.source_name, s.tag]
        .filter(Boolean)
        .join(" ")
        .toLowerCase()
        .includes(q)
    );
    const wire = allWire.filter((w) =>
      [w.title, w.snippet, w.source_name, w.beat, w.desk]
        .filter(Boolean)
        .join(" ")
        .toLowerCase()
        .includes(q)
    );
    return { features, wire };
  }, [search, allFeatures, allWire]);

  const clippedUrls = useMemo(() => new Set(clippings.map((c) => c.url)), [clippings]);

  const toggleClip = (story) => {
    setClippings((prev) =>
      prev.some((c) => c.url === story.url)
        ? prev.filter((c) => c.url !== story.url)
        : [
            {
              headline: story.headline || story.title,
              summary: story.subhead || story.summary || story.snippet || "",
              source_name: story.source_name,
              url: story.url,
              published: story.published,
              editionDate: edition?.meta?.date || "",
            },
            ...prev,
          ]
    );
  };

  const toggleAudio = () => {
    if (!("speechSynthesis" in window) || !edition?.audio_script) {
      alert("Audio briefing isn't supported in this browser.");
      return;
    }
    if (speaking) {
      window.speechSynthesis.cancel();
      setSpeaking(false);
      return;
    }
    window.speechSynthesis.cancel();
    const utt = new SpeechSynthesisUtterance(edition.audio_script);
    utt.lang = "en-KE";
    utt.rate = 0.98;
    utt.onend = () => setSpeaking(false);
    utt.onerror = () => setSpeaking(false);
    setSpeaking(true);
    window.speechSynthesis.speak(utt);
  };

  const tabIndex = TABS.findIndex((t) => t.id === tab);
  const currentDesk = edition?.desks?.[tab];
  const swahiliParas = Array.isArray(edition?.kiswahili_corner?.paragraphs)
    ? edition.kiswahili_corner.paragraphs
    : edition?.kiswahili_corner?.body
    ? [edition.kiswahili_corner.body]
    : [];

  return (
    <div className="app-shell" style={{ "--font-scale": fontScale }}>
      <header className="toolbar">
        <div className="toolbar-group">
          <span className="toolbar-brand">NE</span>
          <button
            className="tb-btn"
            onClick={() => setFontScale((s) => Math.max(0.85, +(s - 0.1).toFixed(2)))}
          >
            A−
          </button>
          <button
            className="tb-btn"
            onClick={() => setFontScale((s) => Math.min(1.3, +(s + 0.1).toFixed(2)))}
          >
            A+
          </button>
          <button
            className={`tb-btn ${theme === "dark" ? "active" : ""}`}
            onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
          >
            {theme === "dark" ? "Day" : "Dark"}
          </button>
          <button
            className={`tb-btn ${speaking ? "active" : ""}`}
            onClick={toggleAudio}
          >
            {speaking ? "Stop" : "Listen"}
          </button>
          <button className="tb-btn" onClick={() => setShowClips(true)}>
            Clips ({clippings.length})
          </button>
          <button className="tb-btn" onClick={() => window.print()}>
            Print
          </button>
        </div>
        <div className="toolbar-group">
          <input
            ref={searchRef}
            className="tb-search"
            type="search"
            placeholder="Search all stories (/)"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <select
            className="tb-select"
            value={selectedFile}
            onChange={(e) => setSelectedFile(e.target.value)}
            aria-label="Edition archive (up to 5 days back)"
          >
            <option value="data/latest.json">Latest Edition</option>
            {archive.map((item) => (
              <option key={item.date} value={item.file}>
                {item.date}
                {item.total_wire ? ` (${item.total_features}+${item.total_wire})` : ""}
              </option>
            ))}
          </select>
        </div>
      </header>

      <main className="paper">
        {loading && <p>Printing tonight's complete edition…</p>}
        {!loading && error && (
          <div className="box accent">
            <h3>Edition Unavailable</h3>
            <p>{error}</p>
          </div>
        )}

        {!loading && !error && edition && (
          <>
            <div className="masthead">
              <div className="masthead-kicker">
                Complete Evening Broadsheet · Zero Algorithms · KSh 0
              </div>
              <h1>{edition.meta.publication}</h1>
              <div className="masthead-meta">
                <span>Issue No. {edition.meta.issue_number}</span>
                <span>{edition.meta.day_label}</span>
                <span>
                  {edition.meta.total_features} Full Stories · {edition.meta.total_wire} Wire Dispatches · {edition.meta.desk_count} Desks
                </span>
                <span>Updated {edition.meta.generated_at_eat}</span>
              </div>
            </div>

            {search.trim() ? (
              <section>
                <div className="page-banner">
                  <h2>Search: “{search}”</h2>
                  <p>
                    {searchHits.features.length} full stories &amp; {searchHits.wire.length} wire dispatches matched.{" "}
                    <button className="link-btn" onClick={() => setSearch("")}>
                      Clear
                    </button>
                  </p>
                </div>
                {searchHits.features.length > 0 && (
                  <div className="grid-2">
                    {searchHits.features.map((s) => (
                      <ArticleCard
                        key={s.id}
                        story={s}
                        isClipped={clippedUrls.has(s.url)}
                        onClip={toggleClip}
                        onOpen={setActiveStory}
                        full={false}
                      />
                    ))}
                  </div>
                )}
                {searchHits.wire.length > 0 && (
                  <div className="wire-section">
                    <div className="wire-header">
                      <h3>Matching Wire Dispatches</h3>
                      <span>{searchHits.wire.length} items</span>
                    </div>
                    <div className="wire-grid">
                      {searchHits.wire.map((w) => (
                        <WireRow
                          key={w.id}
                          item={w}
                          isClipped={clippedUrls.has(w.url)}
                          onClip={toggleClip}
                          showDesk
                        />
                      ))}
                    </div>
                  </div>
                )}
              </section>
            ) : (
              <>
                <nav className="page-nav" aria-label="Newspaper desks">
                  {TABS.map((t) => (
                    <button
                      key={t.id}
                      className={`page-tab ${tab === t.id ? "active" : ""}`}
                      onClick={() => {
                        setTab(t.id);
                        window.scrollTo({ top: 0, behavior: "smooth" });
                      }}
                    >
                      {t.label}
                    </button>
                  ))}
                </nav>

                {tab === "home" && (
                  <section>
                    <h2 className="banner-headline">{edition.meta.front_headline}</h2>
                    <div className="front-grid">
                      <div>
                        <ArticleCard
                          story={edition.lead}
                          isClipped={clippedUrls.has(edition.lead?.url)}
                          onClip={toggleClip}
                          onOpen={setActiveStory}
                          lead
                          full
                        />
                        {edition.lead?.key_facts?.length > 0 && (
                          <div className="box">
                            <h3>Key Facts</h3>
                            <ul className="fact-list">
                              {edition.lead.key_facts.map((f, i) => (
                                <li key={i}>{f}</li>
                              ))}
                            </ul>
                          </div>
                        )}
                        {edition.lead?.why_it_matters && (
                          <div className="box accent">
                            <h3>Why It Matters</h3>
                            <p>{edition.lead.why_it_matters}</p>
                          </div>
                        )}
                      </div>

                      <aside className="col-divider">
                        <div className="box" style={{ marginTop: 0 }}>
                          <h3>Editor's Evening Note</h3>
                          <p>{edition.meta.editors_note}</p>
                        </div>
                        {edition.rapid_briefs?.length > 0 && (
                          <div className="box amber">
                            <h3>Rapid Briefs Across Tonight's Paper</h3>
                            <ul className="fact-list">
                              {edition.rapid_briefs.map((b, i) => (
                                <li key={i}>{b}</li>
                              ))}
                            </ul>
                          </div>
                        )}
                        {edition.kiswahili_corner && (
                          <div className="box teal">
                            <h3>Kona ya Kiswahili — {edition.kiswahili_corner.title}</h3>
                            {swahiliParas.map((p, i) => (
                              <p key={i}>{p}</p>
                            ))}
                            {edition.kiswahili_corner.dholuo_note && (
                              <p style={{ fontStyle: "italic", marginTop: 6 }}>
                                <strong>Dholuo:</strong> {edition.kiswahili_corner.dholuo_note}
                              </p>
                            )}
                          </div>
                        )}
                        <div className="box">
                          <h3>Need Everything at Once?</h3>
                          <p>
                            Open the Complete Wire to scan all {allWire.length} fresh dispatches across every desk in chronological order.
                          </p>
                          <button className="link-btn primary" onClick={() => setTab("wire")}>
                            Open Complete Wire ({allWire.length}) →
                          </button>
                        </div>
                      </aside>
                    </div>

                    <div className="desk-index-head">
                      <span>Across All Desks Tonight</span>
                      <span>Click any desk to read full articles + wire</span>
                    </div>
                    <div className="grid-3">
                      {DESK_ORDER.map((d) => {
                        const desk = edition.desks?.[d.key];
                        if (!desk || ((desk.featured?.length || 0) === 0 && (desk.wire?.length || 0) === 0)) {
                          return null;
                        }
                        const top = desk.featured?.[0];
                        return (
                          <div className="desk-digest-card" key={d.key}>
                            <div className="tag-row" style={{ margin: 0 }}>
                              <span className="tag">{desk.label}</span>
                              <span className="read-meta">
                                {desk.featured?.length || 0} full · {desk.wire?.length || 0} wire
                              </span>
                            </div>
                            {top ? (
                              <>
                                <h4 onClick={() => setActiveStory(top)}>{top.headline}</h4>
                                <p>{top.subhead || top.summary}</p>
                              </>
                            ) : (
                              <p>{desk.wire?.[0]?.title}</p>
                            )}
                            <div style={{ marginTop: "auto", paddingTop: 6 }}>
                              <button
                                className="link-btn"
                                onClick={() => {
                                  setTab(d.key);
                                  window.scrollTo({ top: 0, behavior: "smooth" });
                                }}
                              >
                                Open {desk.label} →
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </section>
                )}

                {currentDesk && (
                  <section>
                    <div className="page-banner">
                      <h2>{currentDesk.label}</h2>
                      <p>
                        {currentDesk.subtitle} · {currentDesk.featured?.length || 0} full broadsheet stories &amp; {currentDesk.wire?.length || 0} wire dispatches
                      </p>
                    </div>

                    {tab === "medicine" ? (
                      (currentDesk.featured || []).map((m) => (
                        <div
                          key={m.id}
                          style={{
                            marginBottom: 30,
                            paddingBottom: 24,
                            borderBottom: "2px solid var(--rule-soft)",
                          }}
                        >
                          <ArticleCard
                            story={m}
                            isClipped={clippedUrls.has(m.url)}
                            onClip={toggleClip}
                            onOpen={setActiveStory}
                            full
                          />
                          {m.key_facts?.length > 0 && (
                            <div className="box">
                              <h3>Clinical Takeaways</h3>
                              <ul className="fact-list">
                                {m.key_facts.map((f, i) => (
                                  <li key={i}>{f}</li>
                                ))}
                              </ul>
                            </div>
                          )}
                          <div className="caveat-grid">
                            <div className="box amber" style={{ margin: 0 }}>
                              <h3>Cost &amp; Kenyan Public Hospital Caveat</h3>
                              <p>{m.caveat_cost_kenya}</p>
                            </div>
                            <div className="box accent" style={{ margin: 0 }}>
                              <h3>Safety &amp; Clinical Pitfall</h3>
                              <p>{m.caveat_safety}</p>
                            </div>
                          </div>
                        </div>
                      ))
                    ) : (
                      <div className={currentDesk.featured?.length > 1 ? "grid-2" : ""}>
                        {(currentDesk.featured || []).map((s) => (
                          <ArticleCard
                            key={s.id}
                            story={s}
                            isClipped={clippedUrls.has(s.url)}
                            onClip={toggleClip}
                            onOpen={setActiveStory}
                            full
                          />
                        ))}
                      </div>
                    )}

                    {(currentDesk.wire || []).length > 0 && (
                      <div className="wire-section">
                        <div className="wire-header">
                          <h3>Complete {currentDesk.label} Wire</h3>
                          <span>{currentDesk.wire.length} additional fresh stories today</span>
                        </div>
                        <div className="wire-grid">
                          {currentDesk.wire.map((w) => (
                            <WireRow
                              key={w.id}
                              item={w}
                              isClipped={clippedUrls.has(w.url)}
                              onClip={toggleClip}
                              showDesk={false}
                            />
                          ))}
                        </div>
                      </div>
                    )}

                    {tab === "kenya" && edition.kiswahili_corner && (
                      <div className="box teal" style={{ marginTop: 22 }}>
                        <h3>Kona ya Kiswahili — {edition.kiswahili_corner.title}</h3>
                        {swahiliParas.map((p, i) => (
                          <p key={i}>{p}</p>
                        ))}
                        {edition.kiswahili_corner.dholuo_note && (
                          <p style={{ marginTop: 8, fontStyle: "italic" }}>
                            <strong>Dholuo touch:</strong> {edition.kiswahili_corner.dholuo_note}
                          </p>
                        )}
                      </div>
                    )}
                  </section>
                )}

                {tab === "wire" && (
                  <section>
                    <div className="page-banner">
                      <h2>Complete Daily Wire</h2>
                      <p>
                        All {allWire.length} fresh dispatches across every beat in chronological order — finite edition, zero algorithm.
                      </p>
                    </div>
                    <div className="chip-bar">
                      <button
                        className={`chip ${wireFilter === "all" ? "active" : ""}`}
                        onClick={() => setWireFilter("all")}
                      >
                        All ({allWire.length})
                      </button>
                      {DESK_ORDER.map((d) => {
                        const count = edition.desks?.[d.key]?.wire?.length || 0;
                        if (!count) return null;
                        return (
                          <button
                            key={d.key}
                            className={`chip ${wireFilter === d.key ? "active" : ""}`}
                            onClick={() => setWireFilter(d.key)}
                          >
                            {d.label} ({count})
                          </button>
                        );
                      })}
                      {(edition.fun_wire || []).length > 0 && (
                        <button
                          className={`chip ${wireFilter === "fun" ? "active" : ""}`}
                          onClick={() => setWireFilter("fun")}
                        >
                          Fun &amp; Memes ({edition.fun_wire.length})
                        </button>
                      )}
                    </div>
                    <div className="wire-grid">
                      {filteredMasterWire.map((w) => (
                        <WireRow
                          key={w.id}
                          item={w}
                          isClipped={clippedUrls.has(w.url)}
                          onClip={toggleClip}
                          showDesk
                        />
                      ))}
                    </div>
                    <div className="end-stamp">
                      — End of Wire ({filteredMasterWire.length} dispatches shown) —
                    </div>
                  </section>
                )}

                {tab === "back" && (
                  <section>
                    <div className="page-banner">
                      <h2>The Back Page</h2>
                      <p>Internet &amp; meme brief, Nairobi banter, comic strip, Quick Sudoku &amp; 6-question quiz</p>
                    </div>
                    <div className="grid-2">
                      <div>
                        <div className="box teal" style={{ marginTop: 0 }}>
                          <h3>Meme &amp; Culture Brief — {edition.back_page?.meme_title}</h3>
                          <p>{edition.back_page?.meme_explainer}</p>
                        </div>
                        {edition.back_page?.banter_link && (
                          <div className="box">
                            <h3>Today's Banter Pick</h3>
                            <p style={{ marginBottom: 8 }}>{edition.back_page.banter_link.title}</p>
                            <a
                              className="link-btn"
                              href={edition.back_page.banter_link.url}
                              target="_blank"
                              rel="noopener noreferrer"
                            >
                              Open on {edition.back_page.banter_link.source_name} ↗
                            </a>
                          </div>
                        )}
                        {edition.back_page?.comic && (
                          <div className="box">
                            <h3>Daily Comic — {edition.back_page.comic.source_name}</h3>
                            <p style={{ marginBottom: 6 }}>{edition.back_page.comic.title}</p>
                            {edition.back_page.comic.image_url && (
                              <img
                                className="comic-img"
                                src={edition.back_page.comic.image_url}
                                alt={edition.back_page.comic.title}
                                loading="lazy"
                              />
                            )}
                            <a
                              className="link-btn"
                              href={edition.back_page.comic.url}
                              target="_blank"
                              rel="noopener noreferrer"
                            >
                              Read original ↗
                            </a>
                          </div>
                        )}
                        {(edition.fun_wire || []).length > 0 && (
                          <div className="box">
                            <h3>More Banter &amp; Culture Wire</h3>
                            {edition.fun_wire.map((w) => (
                              <WireRow
                                key={w.id}
                                item={w}
                                isClipped={clippedUrls.has(w.url)}
                                onClip={toggleClip}
                                showDesk={false}
                              />
                            ))}
                          </div>
                        )}
                      </div>

                      <div>
                        <div className="box" style={{ marginTop: 0 }}>
                          <h3>6×6 Quick Sudoku</h3>
                          <MiniSudoku seed={edition.meta.issue_number || 0} />
                        </div>
                        <div className="box">
                          <h3>Tonight's Cross-Desk Quiz</h3>
                          {(edition.back_page?.quiz || []).map((q, qi) => {
                            const picked = quizPicks[qi];
                            return (
                              <div className="quiz-card" key={qi}>
                                <strong>
                                  {qi + 1}. {q.question}
                                </strong>
                                {(q.options || []).map((opt, oi) => {
                                  let cls = "quiz-opt";
                                  if (picked !== undefined) {
                                    if (oi === q.answer_index) cls += " correct";
                                    else if (oi === picked) cls += " incorrect";
                                  }
                                  return (
                                    <button
                                      key={oi}
                                      className={cls}
                                      onClick={() =>
                                        setQuizPicks((prev) => ({ ...prev, [qi]: oi }))
                                      }
                                    >
                                      {opt}
                                    </button>
                                  );
                                })}
                                {picked !== undefined && (
                                  <p style={{ fontSize: "0.85rem", color: "var(--muted)", marginTop: 4 }}>
                                    {q.explanation}
                                  </p>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    </div>
                    <div className="end-stamp">
                      — End of Tonight's Complete Edition · Archive stores up to 5 days back —
                    </div>
                  </section>
                )}

                <div className="pager">
                  <button
                    className="paper-btn"
                    disabled={tabIndex <= 0}
                    onClick={() => {
                      setTab(TABS[Math.max(0, tabIndex - 1)].id);
                      window.scrollTo({ top: 0, behavior: "smooth" });
                    }}
                  >
                    ← {tabIndex > 0 ? TABS[tabIndex - 1].label : "Prev"}
                  </button>
                  <span>
                    {TABS[tabIndex]?.label} ({tabIndex + 1} / {TABS.length})
                  </span>
                  <button
                    className="paper-btn"
                    disabled={tabIndex >= TABS.length - 1}
                    onClick={() => {
                      setTab(TABS[Math.min(TABS.length - 1, tabIndex + 1)].id);
                      window.scrollTo({ top: 0, behavior: "smooth" });
                    }}
                  >
                    {tabIndex < TABS.length - 1 ? TABS[tabIndex + 1].label : "Next"} →
                  </button>
                </div>
              </>
            )}
          </>
        )}
      </main>

      {activeStory && (
        <div
          className="modal-backdrop"
          onClick={() => setActiveStory(null)}
          role="dialog"
          aria-modal="true"
        >
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <div>
                <span className="tag">{activeStory.tag || activeStory.source_name}</span>
                <h2 style={{ fontFamily: "Playfair Display, serif", margin: "2px 0 6px" }}>
                  {activeStory.headline}
                </h2>
                {activeStory.subhead && (
                  <p className="subhead" style={{ margin: 0 }}>{activeStory.subhead}</p>
                )}
              </div>
              <button className="link-btn" onClick={() => setActiveStory(null)}>
                Close ✕
              </button>
            </div>
            <NewsPhoto
              src={activeStory.image_url}
              alt={activeStory.headline}
              credit={activeStory.image_credit}
              tag={activeStory.source_name}
              lead
            />
            <div className="article-body lead-copy">
              {getParagraphs(activeStory).map((p, idx) => (
                <p key={idx}>{p}</p>
              ))}
            </div>
            {activeStory.pull_quote && (
              <blockquote className="pull-quote">“{activeStory.pull_quote}”</blockquote>
            )}
            {activeStory.key_facts?.length > 0 && (
              <div className="box">
                <h3>Key Facts</h3>
                <ul className="fact-list">
                  {activeStory.key_facts.map((f, i) => (
                    <li key={i}>{f}</li>
                  ))}
                </ul>
              </div>
            )}
            {activeStory.why_it_matters && (
              <div className="box accent">
                <h3>Why It Matters</h3>
                <p>{activeStory.why_it_matters}</p>
              </div>
            )}
            {activeStory.caveat_cost_kenya && (
              <div className="caveat-grid">
                <div className="box amber" style={{ margin: 0 }}>
                  <h3>Cost &amp; Kenyan Public Hospital Caveat</h3>
                  <p>{activeStory.caveat_cost_kenya}</p>
                </div>
                <div className="box accent" style={{ margin: 0 }}>
                  <h3>Safety &amp; Clinical Pitfall</h3>
                  <p>{activeStory.caveat_safety}</p>
                </div>
              </div>
            )}
            <div className="story-footer" style={{ marginTop: 16 }}>
              <span>
                {activeStory.source_name} · {activeStory.published}
              </span>
              <div className="mini-actions">
                <button
                  className={`link-btn ${clippedUrls.has(activeStory.url) ? "clipped" : ""}`}
                  onClick={() => toggleClip(activeStory)}
                >
                  {clippedUrls.has(activeStory.url) ? "Saved" : "Clip"}
                </button>
                <a
                  className="paper-btn"
                  style={{ textDecoration: "none" }}
                  href={activeStory.url}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  Read Original ↗
                </a>
              </div>
            </div>
          </div>
        </div>
      )}

      {showClips && (
        <div
          className="modal-backdrop"
          onClick={() => setShowClips(false)}
          role="dialog"
          aria-modal="true"
        >
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h2 style={{ fontFamily: "Playfair Display, serif", margin: 0 }}>
                Saved Clippings ({clippings.length})
              </h2>
              <button className="link-btn" onClick={() => setShowClips(false)}>
                Close ✕
              </button>
            </div>
            {clippings.length === 0 ? (
              <p>Tap “Clip” on any full story or wire dispatch to save it here.</p>
            ) : (
              clippings.map((c) => (
                <div
                  key={c.url}
                  style={{
                    borderBottom: "1px solid var(--rule-soft)",
                    padding: "10px 0",
                  }}
                >
                  <span className="tag">
                    {c.editionDate} · {c.source_name}
                  </span>
                  <div style={{ fontWeight: 700, marginBottom: 4 }}>{c.headline}</div>
                  {c.summary && (
                    <p style={{ margin: "0 0 6px", fontSize: "0.9rem" }}>{c.summary}</p>
                  )}
                  <div className="mini-actions">
                    <a
                      className="link-btn"
                      href={c.url}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      Source ↗
                    </a>
                    <button
                      className="link-btn"
                      onClick={() =>
                        setClippings((prev) => prev.filter((x) => x.url !== c.url))
                      }
                    >
                      Remove
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}