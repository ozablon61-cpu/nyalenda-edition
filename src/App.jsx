import React, { useEffect, useMemo, useRef, useState } from "react";

const BASE = import.meta.env.BASE_URL;

const PAGES = [
  { id: 0, label: "1. Front" },
  { id: 1, label: "2. Kisumu & Kenya" },
  { id: 2, label: "3. Africa & World" },
  { id: 3, label: "4. Pullout" },
  { id: 4, label: "5. Medicine" },
  { id: 5, label: "6. Back Page" },
];

const WEEK_PULLOUTS = [
  ["Mon", "Clinical Desk"],
  ["Tue", "Cinema & Screen"],
  ["Wed", "Sound & Rhythm"],
  ["Thu", "Silicon & Craft"],
  ["Fri", "Style & Ink"],
  ["Sat", "State & Society"],
  ["Sun", "Wild Earth"],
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
    // ignore storage errors
  }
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

function StoryCard({ story, isClipped, onClip, onOpen, lead = false }) {
  if (!story) return null;
  return (
    <article className="story-card">
      <NewsPhoto
        src={story.image_url}
        alt={story.image_alt || story.headline}
        credit={story.image_credit}
        tag={story.tag || story.source_name}
        lead={lead}
      />
      {story.tag && <span className="tag">{story.tag}</span>}
      <h3
        className={`story-title ${lead ? "lead-title" : ""}`}
        onClick={() => onOpen(story)}
      >
        {story.headline}
      </h3>
      <p className="story-summary">{story.summary}</p>
      <div className="story-footer">
        <span>
          <strong>{story.source_name}</strong> · {story.published}
        </span>
        <div className="mini-actions">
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
            ? "Solved cleanly — time to close the paper."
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
  const [page, setPage] = useState(0);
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
        setEdition(data);
        setQuizPicks({});
        setPage(0);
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
      const tag = document.activeElement?.tagName;
      if (e.key === "Escape") {
        setActiveStory(null);
        setShowClips(false);
        return;
      }
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (e.key === "/") {
        e.preventDefault();
        searchRef.current?.focus();
      } else if (e.key === "ArrowRight" && !activeStory && !showClips) {
        setPage((p) => Math.min(PAGES.length - 1, p + 1));
      } else if (e.key === "ArrowLeft" && !activeStory && !showClips) {
        setPage((p) => Math.max(0, p - 1));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [activeStory, showClips]);

  useEffect(() => {
    return () => {
      if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    };
  }, []);

  const allStories = useMemo(() => {
    if (!edition) return [];
    return [
      edition.lead,
      ...(edition.kenya_local || []),
      ...(edition.africa_world || []),
      ...(edition.pullout?.items || []),
      ...(edition.medicine || []),
    ].filter(Boolean);
  }, [edition]);

  const searchResults = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return [];
    return allStories.filter(
      (s) =>
        (s.headline || "").toLowerCase().includes(q) ||
        (s.summary || "").toLowerCase().includes(q) ||
        (s.source_name || "").toLowerCase().includes(q) ||
        (s.tag || "").toLowerCase().includes(q)
    );
  }, [search, allStories]);

  const clippedUrls = useMemo(
    () => new Set(clippings.map((c) => c.url)),
    [clippings]
  );

  const toggleClip = (story) => {
    setClippings((prev) =>
      prev.some((c) => c.url === story.url)
        ? prev.filter((c) => c.url !== story.url)
        : [
            {
              headline: story.headline,
              summary: story.summary,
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

  const todayShort = (edition?.meta?.day_label || "").slice(0, 3);

  return (
    <div className="app-shell" style={{ "--font-scale": fontScale }}>
      <header className="toolbar">
        <div className="toolbar-group">
          <span className="toolbar-brand">NE</span>
          <button
            className="tb-btn"
            onClick={() => setFontScale((s) => Math.max(0.85, +(s - 0.1).toFixed(2)))}
            title="Smaller text"
          >
            A−
          </button>
          <button
            className="tb-btn"
            onClick={() => setFontScale((s) => Math.min(1.3, +(s + 0.1).toFixed(2)))}
            title="Larger text"
          >
            A+
          </button>
          <button
            className={`tb-btn ${theme === "dark" ? "active" : ""}`}
            onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
          >
            {theme === "dark" ? "Paper Day" : "Supper Dark"}
          </button>
          <button
            className={`tb-btn ${speaking ? "active" : ""}`}
            onClick={toggleAudio}
          >
            {speaking ? "Stop Audio" : "Listen"}
          </button>
          <button className="tb-btn" onClick={() => setShowClips(true)}>
            Clips ({clippings.length})
          </button>
          <button className="tb-btn" onClick={() => window.print()}>
            Print A4
          </button>
        </div>
        <div className="toolbar-group">
          <input
            ref={searchRef}
            className="tb-search"
            type="search"
            placeholder="Search issue (/)"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <select
            className="tb-select"
            value={selectedFile}
            onChange={(e) => setSelectedFile(e.target.value)}
            aria-label="Edition archive"
          >
            <option value="data/latest.json">Latest Edition</option>
            {archive.map((item) => (
              <option key={item.date} value={item.file}>
                {item.date} — {item.pullout_title.split("—")[0].trim()}
              </option>
            ))}
          </select>
        </div>
      </header>

      <main className="paper">
        {loading && <p>Printing tonight's edition…</p>}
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
                Kisumu Evening Broadsheet · Zero Scroll · KSh 0
              </div>
              <h1>{edition.meta.publication}</h1>
              <div className="masthead-meta">
                <span>Issue No. {edition.meta.issue_number}</span>
                <span>{edition.meta.day_label}</span>
                <span>Updated {edition.meta.generated_at_eat}</span>
              </div>
            </div>

            {search.trim() ? (
              <section>
                <div className="page-banner">
                  <h2>Search: “{search}”</h2>
                  <p>
                    {searchResults.length} match(es) in this edition.{" "}
                    <button className="link-btn" onClick={() => setSearch("")}>
                      Clear search
                    </button>
                  </p>
                </div>
                <div className="grid-2">
                  {searchResults.map((s) => (
                    <StoryCard
                      key={s.id}
                      story={s}
                      isClipped={clippedUrls.has(s.url)}
                      onClip={toggleClip}
                      onOpen={setActiveStory}
                    />
                  ))}
                </div>
              </section>
            ) : (
              <>
                <nav className="page-nav" aria-label="Newspaper pages">
                  {PAGES.map((p) => (
                    <button
                      key={p.id}
                      className={`page-tab ${page === p.id ? "active" : ""}`}
                      onClick={() => setPage(p.id)}
                    >
                      {p.label}
                    </button>
                  ))}
                </nav>

                {page === 0 && (
                  <section>
                    <h2 className="banner-headline">
                      {edition.meta.front_headline}
                    </h2>
                    <div className="front-grid">
                      <div>
                        <StoryCard
                          story={edition.lead}
                          isClipped={clippedUrls.has(edition.lead?.url)}
                          onClip={toggleClip}
                          onOpen={setActiveStory}
                          lead
                        />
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
                        <h3
                          style={{
                            fontFamily: "Inter, sans-serif",
                            fontSize: 12,
                            textTransform: "uppercase",
                            letterSpacing: 1,
                            borderBottom: "2px solid var(--rule)",
                            paddingBottom: 4,
                          }}
                        >
                          Inside Tonight's Paper
                        </h3>
                        {(edition.kenya_local || []).slice(0, 2).map((s) => (
                          <div
                            key={s.id}
                            style={{
                              borderBottom: "1px solid var(--rule-soft)",
                              padding: "10px 0",
                            }}
                          >
                            <span className="tag">P.2 · {s.tag}</span>
                            <div
                              className="story-title"
                              style={{ fontSize: "1.02rem" }}
                              onClick={() => setActiveStory(s)}
                            >
                              {s.headline}
                            </div>
                          </div>
                        ))}
                        {(edition.africa_world || []).slice(0, 1).map((s) => (
                          <div
                            key={s.id}
                            style={{
                              borderBottom: "1px solid var(--rule-soft)",
                              padding: "10px 0",
                            }}
                          >
                            <span className="tag">P.3 · {s.tag}</span>
                            <div
                              className="story-title"
                              style={{ fontSize: "1.02rem" }}
                              onClick={() => setActiveStory(s)}
                            >
                              {s.headline}
                            </div>
                          </div>
                        ))}
                        <div className="box teal">
                          <h3>Today's Pullout · Page 4</h3>
                          <p>{edition.pullout?.title}</p>
                        </div>
                      </aside>
                    </div>
                  </section>
                )}

                {page === 1 && (
                  <section>
                    <div className="page-banner">
                      <h2>Kisumu & Kenya</h2>
                      <p>County developments, national affairs & Kona ya Kiswahili</p>
                    </div>
                    <div className="grid-2">
                      {(edition.kenya_local || []).map((s) => (
                        <StoryCard
                          key={s.id}
                          story={s}
                          isClipped={clippedUrls.has(s.url)}
                          onClip={toggleClip}
                          onOpen={setActiveStory}
                        />
                      ))}
                    </div>
                    {edition.kiswahili_corner && (
                      <div className="box teal" style={{ marginTop: 22 }}>
                        <h3>Kona ya Kiswahili — {edition.kiswahili_corner.title}</h3>
                        <p>{edition.kiswahili_corner.body}</p>
                        {edition.kiswahili_corner.dholuo_note && (
                          <p style={{ marginTop: 8, fontStyle: "italic" }}>
                            <strong>Dholuo touch:</strong>{" "}
                            {edition.kiswahili_corner.dholuo_note}
                          </p>
                        )}
                      </div>
                    )}
                  </section>
                )}

                {page === 2 && (
                  <section>
                    <div className="page-banner">
                      <h2>Africa & World</h2>
                      <p>Continental shifts, global developments & screen watch</p>
                    </div>
                    <div className="grid-2">
                      {(edition.africa_world || []).map((s) => (
                        <StoryCard
                          key={s.id}
                          story={s}
                          isClipped={clippedUrls.has(s.url)}
                          onClip={toggleClip}
                          onOpen={setActiveStory}
                        />
                      ))}
                    </div>
                  </section>
                )}

                {page === 3 && (
                  <section>
                    <div className="week-strip">
                      {WEEK_PULLOUTS.map(([d, label]) => (
                        <div
                          key={d}
                          className={`week-day ${todayShort === d ? "today" : ""}`}
                        >
                          <div>{d}</div>
                          <div>{label}</div>
                        </div>
                      ))}
                    </div>
                    <div className="page-banner">
                      <h2>{edition.pullout?.title}</h2>
                      <p>{edition.pullout?.subtitle}</p>
                    </div>
                    <div className="box">
                      <p>{edition.pullout?.intro}</p>
                    </div>
                    <div className="grid-2">
                      {(edition.pullout?.items || []).map((s) => (
                        <StoryCard
                          key={s.id}
                          story={s}
                          isClipped={clippedUrls.has(s.url)}
                          onClip={toggleClip}
                          onOpen={setActiveStory}
                        />
                      ))}
                    </div>
                  </section>
                )}

                {page === 4 && (
                  <section>
                    <div className="page-banner">
                      <h2>Medicine & Kenyan Bedside Caveats</h2>
                      <p>
                        Evidence updates paired strictly with cost, generic & safety
                        reality for educational reading — not personal medical advice.
                      </p>
                    </div>
                    {(edition.medicine || []).map((m) => (
                      <div key={m.id} style={{ marginBottom: 26 }}>
                        <StoryCard
                          story={m}
                          isClipped={clippedUrls.has(m.url)}
                          onClip={toggleClip}
                          onOpen={setActiveStory}
                        />
                        <div className="caveat-grid">
                          <div className="box amber" style={{ margin: 0 }}>
                            <h3>Cost & Kenyan Public Hospital Caveat</h3>
                            <p>{m.caveat_cost_kenya}</p>
                          </div>
                          <div className="box accent" style={{ margin: 0 }}>
                            <h3>Safety & Clinical Pitfall</h3>
                            <p>{m.caveat_safety}</p>
                          </div>
                        </div>
                      </div>
                    ))}
                  </section>
                )}

                {page === 5 && (
                  <section>
                    <div className="page-banner">
                      <h2>The Back Page</h2>
                      <p>Memes decoded, comic strip, Quick Sudoku & tonight's quiz</p>
                    </div>
                    <div className="grid-2">
                      <div>
                        <div className="box teal" style={{ marginTop: 0 }}>
                          <h3>Meme & Culture Brief — {edition.back_page?.meme_title}</h3>
                          <p>{edition.back_page?.meme_explainer}</p>
                        </div>

                        {edition.back_page?.banter_link && (
                          <div className="box">
                            <h3>Today's Banter Link</h3>
                            <p style={{ marginBottom: 8 }}>
                              {edition.back_page.banter_link.title}
                            </p>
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
                            <p style={{ marginBottom: 6 }}>
                              {edition.back_page.comic.title}
                            </p>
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
                      </div>

                      <div>
                        <div className="box" style={{ marginTop: 0 }}>
                          <h3>6×6 Quick Sudoku</h3>
                          <MiniSudoku seed={edition.meta.issue_number || 0} />
                        </div>

                        <div className="box">
                          <h3>Tonight's 3-Question News Quiz</h3>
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
                      — End of Tonight's Edition · Close the tab and go rest —
                    </div>
                  </section>
                )}

                <div className="pager">
                  <button
                    className="paper-btn"
                    disabled={page === 0}
                    onClick={() => {
                      setPage((p) => p - 1);
                      window.scrollTo({ top: 0, behavior: "smooth" });
                    }}
                  >
                    ← Prev Page
                  </button>
                  <span>
                    Page {page + 1} of {PAGES.length}
                  </span>
                  <button
                    className="paper-btn"
                    disabled={page === PAGES.length - 1}
                    onClick={() => {
                      setPage((p) => p + 1);
                      window.scrollTo({ top: 0, behavior: "smooth" });
                    }}
                  >
                    Next Page →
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
                <h2 style={{ fontFamily: "Playfair Display, serif", margin: 0 }}>
                  {activeStory.headline}
                </h2>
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
            <p>{activeStory.summary}</p>
            {activeStory.why_it_matters && (
              <div className="box accent">
                <h3>Why It Matters</h3>
                <p>{activeStory.why_it_matters}</p>
              </div>
            )}
            <div className="story-footer" style={{ marginTop: 14 }}>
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
                  Read Full Article ↗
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
              <p>Click “Clip” on any story to save it here for later reading.</p>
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
                  <p style={{ margin: "0 0 6px", fontSize: "0.9rem" }}>{c.summary}</p>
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