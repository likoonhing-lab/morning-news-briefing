(function () {
  "use strict";

  var synth = window.speechSynthesis;
  var supportsSpeech = Boolean(synth && typeof window.SpeechSynthesisUtterance === "function");

  var bar = document.getElementById("reader-controls");
  var toggleBtn = document.getElementById("reader-toggle");
  var toggleLabel = document.getElementById("reader-toggle-label");
  var iconPlay = document.getElementById("reader-icon-play");
  var iconPause = document.getElementById("reader-icon-pause");
  var stopBtn = document.getElementById("reader-stop");
  var prevBtn = document.getElementById("reader-prev");
  var nextBtn = document.getElementById("reader-next");
  var rateSelect = document.getElementById("reader-rate");
  var voiceSelect = document.getElementById("reader-voice");
  var statusEl = document.getElementById("reader-status");
  var noteEl = document.getElementById("reader-note");
  var langButtons = document.querySelectorAll(".lang-btn");

  if (!bar || !toggleBtn) return;

  var i18nData = null;
  var i18nEl = document.getElementById("briefing-i18n");
  if (i18nEl) {
    try {
      i18nData = JSON.parse(i18nEl.textContent || "{}");
    } catch (err) {
      i18nData = null;
    }
  }

  var state = {
    lang: "en",
    segments: [],
    currentIndex: -1,
    speaking: false,
    paused: false,
    runId: 0,
    keepAliveTimer: null,
    voices: [],
    hasCantoneseVoice: true
  };

  function getPack() {
    if (!i18nData) return null;
    return i18nData[state.lang] || i18nData.en || null;
  }

  function cleanText(raw) {
    return (raw || "").replace(/\s+/g, " ").trim();
  }

  function setSvgVisible(el, visible) {
    if (!el) return;
    if (visible) {
      el.removeAttribute("hidden");
    } else {
      el.setAttribute("hidden", "");
    }
  }

  function showNote(msg) {
    if (!noteEl) return;
    if (!msg) {
      noteEl.textContent = "";
      noteEl.setAttribute("hidden", "");
    } else {
      noteEl.textContent = msg;
      noteEl.removeAttribute("hidden");
    }
  }

  function splitIntoChunks(text) {
    var cleaned = cleanText(text);
    if (!cleaned) return [];

    if (state.lang === "yue") {
      // Split Cantonese / Traditional Chinese on CJK sentence and clause punctuation
      var zhParts = cleaned.match(/[^。！？.!?]+[。！？.!?]+|[^。！？.!?]+$/g) || [cleaned];
      var zhChunks = [];
      for (var z = 0; z < zhParts.length; z++) {
        var zp = cleanText(zhParts[z]);
        if (!zp) continue;
        if (zp.length <= 120) {
          zhChunks.push(zp);
        } else {
          var subZh = zp.split(/(?<=[，；：、,;:])/);
          var zBuf = "";
          for (var zs = 0; zs < subZh.length; zs++) {
            var part = subZh[zs];
            if (zBuf && (zBuf.length + part.length) > 120) {
              zhChunks.push(cleanText(zBuf));
              zBuf = part;
            } else {
              zBuf += part;
            }
          }
          if (zBuf) zhChunks.push(cleanText(zBuf));
        }
      }
      return zhChunks;
    }

    // English sentence chunking (protects common abbreviations)
    var protectedText = cleaned;
    var abbrevs = ["Mr.", "Mrs.", "Ms.", "Dr.", "Prof.", "St.", "Gen.", "Rep.", "Sen.", "U.S.", "U.K.", "E.U.", "a.m.", "p.m.", "e.g.", "i.e.", "vs."];
    for (var i = 0; i < abbrevs.length; i++) {
      var ab = abbrevs[i];
      protectedText = protectedText.split(ab).join(ab.replace(/\./g, "\u0000"));
    }

    var parts = protectedText.match(/[^.!?]+[.!?]+(?:\s|$)|[^.!?]+$/g) || [cleaned];
    var chunks = [];
    for (var j = 0; j < parts.length; j++) {
      var piece = cleanText(parts[j].replace(/\u0000/g, "."));
      if (!piece) continue;
      if (piece.length <= 240) {
        chunks.push(piece);
      } else {
        var subParts = piece.split(/(?<=[,;:])\s+/);
        var buf = "";
        for (var k = 0; k < subParts.length; k++) {
          var sub = subParts[k];
          if (buf && (buf.length + sub.length + 1) > 220) {
            chunks.push(cleanText(buf));
            buf = sub;
          } else {
            buf = buf ? buf + " " + sub : sub;
          }
        }
        if (buf) chunks.push(cleanText(buf));
      }
    }
    return chunks;
  }

  function applyLanguageToDom(lang) {
    if (!i18nData || !i18nData[lang]) return;
    var p = i18nData[lang];

    document.documentElement.lang = p.html_lang || (lang === "yue" ? "zh-HK" : "en-GB");
    document.title = p.page_title || document.title;

    var setText = function (id, val) {
      var el = document.getElementById(id);
      if (el && typeof val === "string") el.textContent = val;
    };

    setText("nav-brand", p.nav_brand);
    setText("nav-sources", p.nav_sources);
    setText("edition-meta-text", p.edition_meta);
    setText("edge-tip-label", p.edge_tip);
    setText("masthead-title", p.masthead_title);
    setText("masthead-lead", p.masthead_lead);
    setText("stat-stories", p.stat_stories);
    setText("stat-listen", p.stat_listen);
    setText("stat-schedule", p.stat_schedule);
    setText("sign-off-text", p.sign_off);
    setText("sources-heading", p.sources_heading);
    setText("sources-note", p.sources_note);
    setText("site-footer-text", p.footer);

    // Sections
    if (p.sections) {
      var secIds = Object.keys(p.sections);
      for (var i = 0; i < secIds.length; i++) {
        var sid = secIds[i];
        var sc = p.sections[sid];
        var navLink = document.querySelector('[data-sec-nav="' + sid + '"]');
        if (navLink) navLink.textContent = sc.short_label;
        var kicker = document.querySelector('[data-sec-kicker="' + sid + '"]');
        if (kicker) kicker.textContent = sc.heading;
        var intro = document.querySelector('[data-sec-intro="' + sid + '"]');
        if (intro) intro.textContent = sc.spoken_intro;
        var srcGroup = document.querySelector('[data-src-group="' + sid + '"]');
        if (srcGroup) srcGroup.textContent = sc.heading;
      }
    }

    // Stories
    if (p.stories) {
      var storyIds = Object.keys(p.stories);
      for (var j = 0; j < storyIds.length; j++) {
        var stId = storyIds[j];
        var st = p.stories[stId];
        var art = document.getElementById(stId);
        if (art) {
          var ordEl = art.querySelector(".story-ordinal");
          if (ordEl) ordEl.textContent = st.ordinal;
          var titleEl = art.querySelector(".story-title-text");
          if (titleEl) titleEl.textContent = st.headline;
          var sumEl = art.querySelector(".story-summary-text");
          if (sumEl) sumEl.textContent = st.summary;
          var credEl = art.querySelector(".story-credit");
          if (credEl) credEl.textContent = st.credit;
          var listenBtn = art.querySelector(".story-listen");
          if (listenBtn && !listenBtn.classList.contains("is-active")) {
            listenBtn.textContent = p.btn_listen;
          }
          var extLink = art.querySelector(".story-ext");
          if (extLink) extLink.textContent = p.btn_open_src;
        }
        var srcLi = document.querySelector('[data-src-item="' + stId + '"]');
        if (srcLi) {
          var srcA = srcLi.querySelector("a");
          if (srcA) srcA.textContent = st.source_title;
          var srcOut = srcLi.querySelector(".src-outlet");
          if (srcOut) srcOut.textContent = "\u2014 " + st.source_outlet;
        }
      }
    }

    for (var b = 0; b < langButtons.length; b++) {
      var btn = langButtons[b];
      var isSel = btn.getAttribute("data-lang") === lang;
      btn.classList.toggle("is-active", isSel);
      btn.setAttribute("aria-pressed", isSel ? "true" : "false");
    }
  }

  function buildSegments() {
    var segs = [];
    var pack = getPack();

    var masthead = document.querySelector(".masthead");
    if (masthead) {
      var titleEl = masthead.querySelector(".masthead-title");
      var leadEl = masthead.querySelector(".masthead-lead");
      var introChunks = []
        .concat(splitIntoChunks(titleEl ? titleEl.textContent : ""))
        .concat(splitIntoChunks(leadEl ? leadEl.textContent : ""));
      if (introChunks.length) {
        segs.push({
          id: "intro",
          label: pack ? pack.label_intro : "Opening",
          el: masthead,
          chunks: introChunks,
          isStory: false
        });
      }
    }

    var sections = document.querySelectorAll(".briefing-section");
    for (var s = 0; s < sections.length; s++) {
      var sec = sections[s];
      var secHeading = sec.querySelector(".section-spoken-heading");
      var kickerEl = sec.querySelector(".section-kicker");
      var secName = cleanText(kickerEl ? kickerEl.textContent : "Section");
      if (secHeading) {
        segs.push({
          id: sec.id + "-intro",
          label: secName,
          el: secHeading,
          chunks: splitIntoChunks(secHeading.textContent),
          isStory: false
        });
      }

      var articles = sec.querySelectorAll("article.story");
      for (var a = 0; a < articles.length; a++) {
        var art = articles[a];
        var h3 = art.querySelector(".story-headline");
        var body = art.querySelector(".story-body");

        var headlineClone = h3 ? h3.cloneNode(true) : null;
        if (headlineClone) {
          var marker = headlineClone.querySelector(".story-marker");
          if (marker && marker.parentNode) marker.parentNode.removeChild(marker);
        }
        var headlineText = headlineClone ? cleanText(headlineClone.textContent) : "";
        var bodyText = body ? cleanText(body.textContent) : "";

        var storyChunks = []
          .concat(splitIntoChunks(headlineText))
          .concat(splitIntoChunks(bodyText));

        if (storyChunks.length) {
          segs.push({
            id: art.id,
            label: secName + " · " + (a + 1) + "/" + articles.length,
            el: art,
            chunks: storyChunks,
            isStory: true
          });
        }
      }
    }

    var signOff = document.querySelector(".sign-off");
    if (signOff) {
      var signOffChunks = splitIntoChunks(signOff.textContent);
      if (signOffChunks.length) {
        segs.push({
          id: "sign-off",
          label: pack ? pack.label_closing : "Closing",
          el: signOff,
          chunks: signOffChunks,
          isStory: false
        });
      }
    }

    state.segments = segs;
  }

  function isCantoneseVoice(v) {
    var lang = (v.lang || "").toLowerCase().replace("_", "-");
    var name = (v.name || "").toLowerCase();
    return (
      lang === "zh-hk" ||
      lang.indexOf("yue") === 0 ||
      lang.indexOf("zh-hk") === 0 ||
      /cantonese|hong kong|hiumaan|hiugaai|wanlung|sinji|sin-ji|tracy|danny|廣東話|粵語/.test(name)
    );
  }

  function scoreVoiceForLang(v, targetLang) {
    var lang = (v.lang || "").toLowerCase().replace("_", "-");
    var name = (v.name || "").toLowerCase();

    if (targetLang === "yue") {
      if (isCantoneseVoice(v)) {
        var score = 100;
        if (/natural|neural|online|enhanced|premium/.test(name)) score += 30;
        if (/hiumaan|wanlung|hiugaai|sinji|sin-ji/.test(name)) score += 20;
        if (/google/.test(name)) score += 10;
        if (/microsoft/.test(name)) score += 8;
        return score;
      }
      if (lang.indexOf("zh-tw") === 0) return 35;
      if (lang.indexOf("zh") === 0) return 25;
      return -1;
    }

    var enScore = 0;
    if (lang === "en-gb") enScore += 40;
    else if (lang.indexOf("en-gb") === 0) enScore += 38;
    else if (lang === "en-hk") enScore += 30;
    else if (lang === "en-us") enScore += 24;
    else if (lang.indexOf("en") === 0) enScore += 18;
    else return -1;

    if (/natural|neural|online|enhanced|premium/.test(name)) enScore += 25;
    if (/libby|sonia|ryan|oliver|serena|daniel|kate|martha/.test(name)) enScore += 14;
    if (/google uk english/.test(name)) enScore += 12;
    if (/microsoft/.test(name)) enScore += 6;
    if (/compact|espeak|festival/.test(name)) enScore -= 10;
    return enScore;
  }

  function populateVoices() {
    if (!voiceSelect || !supportsSpeech) return;
    var all = synth.getVoices() || [];
    var scored = [];
    var foundCantonese = false;

    for (var i = 0; i < all.length; i++) {
      if (state.lang === "yue" && isCantoneseVoice(all[i])) foundCantonese = true;
      var sc = scoreVoiceForLang(all[i], state.lang);
      if (sc >= 0) scored.push({ voice: all[i], score: sc });
    }

    scored.sort(function (a, b) {
      if (b.score !== a.score) return b.score - a.score;
      return a.voice.name.localeCompare(b.voice.name);
    });

    state.hasCantoneseVoice = state.lang !== "yue" || foundCantonese || all.length === 0;
    var list = scored.length ? scored : all.map(function (v) { return { voice: v, score: 0 }; });
    state.voices = list.map(function (x) { return x.voice; });

    var storageKey = "briefing-voice-" + state.lang;
    var prevSelected = "";
    try {
      prevSelected = localStorage.getItem(storageKey) || "";
    } catch (err) {
      prevSelected = "";
    }

    voiceSelect.innerHTML = "";
    for (var j = 0; j < state.voices.length; j++) {
      var v = state.voices[j];
      var opt = document.createElement("option");
      opt.value = v.name;
      var shortLang = (v.lang || "").replace("_", "-");
      var displayName = v.name.replace(/^Microsoft\s+/, "").replace(/\s+Online\s+\(Natural\)/, " (Natural)");
      opt.textContent = shortLang ? displayName + " · " + shortLang : displayName;
      voiceSelect.appendChild(opt);
    }

    if (prevSelected) {
      for (var k = 0; k < state.voices.length; k++) {
        if (state.voices[k].name === prevSelected) {
          voiceSelect.value = prevSelected;
          break;
        }
      }
    }
    if (!voiceSelect.value && state.voices.length) {
      voiceSelect.value = state.voices[0].name;
    }
    voiceSelect.disabled = state.voices.length === 0;

    if (state.lang === "yue" && all.length > 0 && !foundCantonese) {
      showNote("呢個瀏覽器未安裝廣東話語音（zh-HK）；建議用 Microsoft Edge 或 Safari 打開，即可用自然香港廣東話朗讀。");
    } else {
      showNote("");
    }
  }

  function getSelectedVoice() {
    if (!voiceSelect || !voiceSelect.value) return state.voices[0] || null;
    for (var i = 0; i < state.voices.length; i++) {
      if (state.voices[i].name === voiceSelect.value) return state.voices[i];
    }
    return state.voices[0] || null;
  }

  function getRate() {
    var val = rateSelect ? parseFloat(rateSelect.value) : 1.0;
    return isFinite(val) && val >= 0.5 && val <= 2.0 ? val : 1.0;
  }

  function clearHighlight() {
    var pack = getPack();
    var listenLabel = pack ? pack.btn_listen : "Listen \u25b8";
    var active = document.querySelectorAll(".is-reading");
    for (var i = 0; i < active.length; i++) {
      active[i].classList.remove("is-reading");
    }
    var activeStoryBtns = document.querySelectorAll(".story-listen.is-active");
    for (var j = 0; j < activeStoryBtns.length; j++) {
      activeStoryBtns[j].classList.remove("is-active");
      activeStoryBtns[j].textContent = listenLabel;
    }
  }

  function highlightSegment(seg) {
    var pack = getPack();
    var readingLabel = pack ? pack.btn_reading : "Reading\u2026";
    clearHighlight();
    if (!seg || !seg.el) return;
    seg.el.classList.add("is-reading");
    if (seg.isStory) {
      var storyBtn = seg.el.querySelector(".story-listen");
      if (storyBtn) {
        storyBtn.classList.add("is-active");
        storyBtn.textContent = readingLabel;
      }
    }
    var rect = seg.el.getBoundingClientRect();
    var viewH = window.innerHeight || document.documentElement.clientHeight;
    if (rect.top < 78 || rect.bottom > viewH - 40) {
      try {
        seg.el.scrollIntoView({ behavior: "smooth", block: "center" });
      } catch (err) {
        seg.el.scrollIntoView();
      }
    }
  }

  function updateUI() {
    var pack = getPack();
    var active = state.speaking || state.paused;
    bar.classList.toggle("is-active", active);
    stopBtn.disabled = !active;
    prevBtn.disabled = !active;
    nextBtn.disabled = !active;

    if (state.speaking && !state.paused) {
      toggleLabel.textContent = pack ? pack.btn_pause : "Pause";
      toggleBtn.setAttribute("aria-pressed", "true");
      toggleBtn.setAttribute("aria-label", pack ? pack.btn_pause : "Pause reading aloud");
      setSvgVisible(iconPlay, false);
      setSvgVisible(iconPause, true);
    } else if (state.paused) {
      toggleLabel.textContent = pack ? pack.btn_resume : "Resume";
      toggleBtn.setAttribute("aria-pressed", "false");
      toggleBtn.setAttribute("aria-label", pack ? pack.btn_resume : "Resume reading aloud");
      setSvgVisible(iconPlay, true);
      setSvgVisible(iconPause, false);
    } else {
      toggleLabel.textContent = pack ? pack.btn_read : "Read aloud";
      toggleBtn.setAttribute("aria-pressed", "false");
      toggleBtn.setAttribute("aria-label", pack ? pack.btn_read : "Read this news briefing aloud");
      setSvgVisible(iconPlay, true);
      setSvgVisible(iconPause, false);
    }

    if (!statusEl) return;
    if (active && state.segments[state.currentIndex]) {
      var prefix = state.paused ? (pack ? pack.status_paused : "Paused") : (pack ? pack.status_reading : "Reading");
      statusEl.textContent = prefix + " · " + state.segments[state.currentIndex].label;
    } else {
      var totalStories = state.segments.filter(function (s) { return s.isStory; }).length;
      statusEl.textContent = pack ? pack.status_ready : ("Ready · " + totalStories + " stories");
    }
  }

  function stopKeepAlive() {
    if (state.keepAliveTimer) {
      clearInterval(state.keepAliveTimer);
      state.keepAliveTimer = null;
    }
  }

  function startKeepAlive() {
    stopKeepAlive();
    state.keepAliveTimer = setInterval(function () {
      if (state.speaking && !state.paused && synth.speaking && !synth.paused) {
        synth.pause();
        synth.resume();
      }
    }, 10000);
  }

  function stopAll(keepStatus) {
    state.runId += 1;
    stopKeepAlive();
    if (supportsSpeech) {
      try {
        synth.cancel();
      } catch (err) {
        // ignore cancellation quirks
      }
    }
    state.speaking = false;
    state.paused = false;
    state.currentIndex = -1;
    clearHighlight();
    updateUI();
    if (keepStatus && statusEl) {
      statusEl.textContent = keepStatus;
    }
  }

  function speakSegmentChunk(segIdx, chunkIdx, runId) {
    if (runId !== state.runId) return;
    if (segIdx >= state.segments.length) {
      var pack = getPack();
      stopAll(pack ? pack.status_done : "Finished reading briefing");
      return;
    }

    var seg = state.segments[segIdx];
    if (chunkIdx >= seg.chunks.length) {
      setTimeout(function () {
        if (runId !== state.runId) return;
        speakSegmentChunk(segIdx + 1, 0, runId);
      }, seg.isStory ? 380 : 220);
      return;
    }

    if (chunkIdx === 0) {
      state.currentIndex = segIdx;
      highlightSegment(seg);
      updateUI();
    }

    var utt = new SpeechSynthesisUtterance(seg.chunks[chunkIdx]);
    var chosenVoice = getSelectedVoice();
    if (chosenVoice) {
      utt.voice = chosenVoice;
      utt.lang = chosenVoice.lang || (state.lang === "yue" ? "zh-HK" : "en-GB");
    } else {
      utt.lang = state.lang === "yue" ? "zh-HK" : "en-GB";
    }
    utt.rate = getRate();
    utt.pitch = 1.0;

    utt.onend = function () {
      if (runId !== state.runId) return;
      speakSegmentChunk(segIdx, chunkIdx + 1, runId);
    };

    utt.onerror = function (ev) {
      if (runId !== state.runId) return;
      if (ev && (ev.error === "canceled" || ev.error === "interrupted")) return;
      speakSegmentChunk(segIdx, chunkIdx + 1, runId);
    };

    synth.speak(utt);
  }

  function startFrom(segIndex) {
    if (!supportsSpeech) return;
    if (!state.segments.length) buildSegments();
    if (!state.segments.length) return;
    var clamped = Math.max(0, Math.min(segIndex, state.segments.length - 1));
    stopAll();
    state.runId += 1;
    var runId = state.runId;
    state.speaking = true;
    state.paused = false;
    state.currentIndex = clamped;
    updateUI();
    startKeepAlive();
    speakSegmentChunk(clamped, 0, runId);
  }

  function findSegmentIndexById(id) {
    for (var i = 0; i < state.segments.length; i++) {
      if (state.segments[i].id === id) return i;
    }
    return 0;
  }

  function findAdjacentStory(dir) {
    if (!state.segments.length) return -1;
    var i = state.currentIndex + dir;
    while (i >= 0 && i < state.segments.length) {
      if (state.segments[i].isStory) return i;
      i += dir;
    }
    return dir > 0 ? state.segments.length - 1 : 0;
  }

  function setLanguage(lang) {
    if (!i18nData || !i18nData[lang]) return;
    var wasPlaying = state.speaking || state.paused;
    var resumeSegId = (wasPlaying && state.segments[state.currentIndex]) ? state.segments[state.currentIndex].id : "";

    state.lang = lang;
    try {
      localStorage.setItem("briefing-lang", lang);
    } catch (err) {
      // ignore storage errors
    }

    if (wasPlaying) stopAll();
    applyLanguageToDom(lang);
    buildSegments();
    populateVoices();
    updateUI();

    if (wasPlaying && resumeSegId && supportsSpeech) {
      startFrom(findSegmentIndexById(resumeSegId));
    }
  }

  // Restore saved playback rate & language
  try {
    var savedRate = localStorage.getItem("briefing-rate");
    if (savedRate && rateSelect) {
      for (var r = 0; r < rateSelect.options.length; r++) {
        if (rateSelect.options[r].value === savedRate) {
          rateSelect.value = savedRate;
          break;
        }
      }
    }
    var savedLang = localStorage.getItem("briefing-lang");
    if (savedLang && i18nData && i18nData[savedLang]) {
      state.lang = savedLang;
    }
  } catch (err) {
    // ignore storage errors
  }

  // Bind language toggle buttons
  for (var lb = 0; lb < langButtons.length; lb++) {
    langButtons[lb].addEventListener("click", function () {
      var target = this.getAttribute("data-lang");
      if (target && target !== state.lang) {
        setLanguage(target);
      }
    });
  }

  if (!supportsSpeech) {
    showNote("Built-in speech is unavailable in this browser. Open this page in Microsoft Edge and press Ctrl + Shift + U to listen.");
    toggleBtn.disabled = true;
    if (rateSelect) rateSelect.disabled = true;
    if (voiceSelect) voiceSelect.disabled = true;
    applyLanguageToDom(state.lang);
    buildSegments();
    return;
  }

  toggleBtn.addEventListener("click", function () {
    if (state.speaking && !state.paused) {
      try {
        synth.pause();
        state.paused = true;
        updateUI();
      } catch (err) {
        stopAll();
      }
    } else if (state.paused) {
      try {
        synth.resume();
        state.paused = false;
        updateUI();
      } catch (err) {
        startFrom(Math.max(0, state.currentIndex));
      }
    } else {
      startFrom(0);
    }
  });

  stopBtn.addEventListener("click", function () {
    stopAll();
  });

  prevBtn.addEventListener("click", function () {
    if (state.currentIndex < 0) return;
    var target = findAdjacentStory(-1);
    if (target >= 0) startFrom(target);
  });

  nextBtn.addEventListener("click", function () {
    if (state.currentIndex < 0) return;
    var target = findAdjacentStory(1);
    if (target >= 0) startFrom(target);
  });

  if (rateSelect) {
    rateSelect.addEventListener("change", function () {
      try {
        localStorage.setItem("briefing-rate", rateSelect.value);
      } catch (err) {
        // ignore storage errors
      }
      if (state.speaking) {
        startFrom(Math.max(0, state.currentIndex));
      }
    });
  }

  if (voiceSelect) {
    voiceSelect.addEventListener("change", function () {
      try {
        localStorage.setItem("briefing-voice-" + state.lang, voiceSelect.value);
      } catch (err) {
        // ignore storage errors
      }
      if (state.speaking) {
        startFrom(Math.max(0, state.currentIndex));
      }
    });
  }

  document.addEventListener("click", function (ev) {
    var btn = ev.target && ev.target.closest ? ev.target.closest(".story-listen") : null;
    if (!btn) return;
    var storyId = btn.getAttribute("data-story-id");
    if (!storyId) return;
    if (!state.segments.length) buildSegments();
    var idx = findSegmentIndexById(storyId);
    if (state.speaking && !state.paused && state.currentIndex === idx) {
      stopAll();
    } else {
      startFrom(idx);
    }
  });

  window.addEventListener("beforeunload", function () { stopAll(); });
  window.addEventListener("pagehide", function () { stopAll(); });

  applyLanguageToDom(state.lang);
  buildSegments();
  populateVoices();
  if (typeof synth.addEventListener === "function") {
    synth.addEventListener("voiceschanged", populateVoices);
  } else {
    synth.onvoiceschanged = populateVoices;
  }
  updateUI();
})();
