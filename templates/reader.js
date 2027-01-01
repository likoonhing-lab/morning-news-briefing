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
  var unsupportedEl = document.getElementById("reader-unsupported");

  if (!bar || !toggleBtn) return;

  if (!supportsSpeech) {
    if (unsupportedEl) unsupportedEl.hidden = false;
    toggleBtn.disabled = true;
    if (rateSelect) rateSelect.disabled = true;
    if (voiceSelect) voiceSelect.disabled = true;
    return;
  }

  var state = {
    segments: [],
    currentIndex: -1,
    speaking: false,
    paused: false,
    runId: 0,
    keepAliveTimer: null,
    voices: []
  };

  function cleanText(raw) {
    return (raw || "").replace(/\s+/g, " ").trim();
  }

  function splitIntoChunks(text) {
    var cleaned = cleanText(text);
    if (!cleaned) return [];

    // Protect common abbreviations before splitting on sentence boundaries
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
      // Keep chunks modest (~220 chars) to avoid Chromium's long-utterance cutoff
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

  function buildSegments() {
    var segs = [];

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
          label: "Opening",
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

        // Read clean spoken headline without visual numeric badge ("01")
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
            label: secName + " · " + (a + 1) + " of " + articles.length,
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
          label: "Closing",
          el: signOff,
          chunks: signOffChunks,
          isStory: false
        });
      }
    }

    state.segments = segs;
  }

  function scoreVoice(v) {
    var lang = (v.lang || "").toLowerCase();
    var name = (v.name || "").toLowerCase();
    var score = 0;

    if (lang === "en-gb") score += 40;
    else if (lang.indexOf("en-gb") === 0 || lang.indexOf("en_gb") === 0) score += 38;
    else if (lang === "en-hk") score += 30;
    else if (lang === "en-us") score += 24;
    else if (lang.indexOf("en") === 0) score += 18;
    else return -1;

    if (/natural|neural|online|enhanced|premium/.test(name)) score += 25;
    if (/libby|sonia|ryan|oliver|serena|daniel|kate|martha/.test(name)) score += 14;
    if (/google uk english/.test(name)) score += 12;
    if (/microsoft/.test(name)) score += 6;
    if (/compact|espeak|festival/.test(name)) score -= 10;
    return score;
  }

  function populateVoices() {
    if (!voiceSelect) return;
    var all = synth.getVoices() || [];
    var english = [];
    for (var i = 0; i < all.length; i++) {
      var sc = scoreVoice(all[i]);
      if (sc >= 0) {
        english.push({ voice: all[i], score: sc });
      }
    }
    english.sort(function (a, b) {
      if (b.score !== a.score) return b.score - a.score;
      return a.voice.name.localeCompare(b.voice.name);
    });

    // If a device exposes only non-English voices, keep all as fallback
    var list = english.length ? english : all.map(function (v) { return { voice: v, score: 0 }; });
    state.voices = list.map(function (x) { return x.voice; });

    var prevSelected = "";
    try {
      prevSelected = localStorage.getItem("briefing-voice-name") || voiceSelect.value || "";
    } catch (err) {
      prevSelected = voiceSelect.value || "";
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
    var active = document.querySelectorAll(".is-reading");
    for (var i = 0; i < active.length; i++) {
      active[i].classList.remove("is-reading");
    }
    var activeStoryBtns = document.querySelectorAll(".story-listen.is-active");
    for (var j = 0; j < activeStoryBtns.length; j++) {
      activeStoryBtns[j].classList.remove("is-active");
      activeStoryBtns[j].textContent = "Listen \u25b8";
    }
  }

  function highlightSegment(seg) {
    clearHighlight();
    if (!seg || !seg.el) return;
    seg.el.classList.add("is-reading");
    if (seg.isStory) {
      var storyBtn = seg.el.querySelector(".story-listen");
      if (storyBtn) {
        storyBtn.classList.add("is-active");
        storyBtn.textContent = "Reading\u2026";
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
    var active = state.speaking || state.paused;
    bar.classList.toggle("is-active", active);
    stopBtn.disabled = !active;
    prevBtn.disabled = !active;
    nextBtn.disabled = !active;

    function setSvgVisible(el, visible) {
      if (!el) return;
      if (visible) {
        el.removeAttribute("hidden");
      } else {
        el.setAttribute("hidden", "");
      }
    }

    if (state.speaking && !state.paused) {
      toggleLabel.textContent = "Pause";
      toggleBtn.setAttribute("aria-pressed", "true");
      toggleBtn.setAttribute("aria-label", "Pause reading aloud");
      setSvgVisible(iconPlay, false);
      setSvgVisible(iconPause, true);
    } else if (state.paused) {
      toggleLabel.textContent = "Resume";
      toggleBtn.setAttribute("aria-pressed", "false");
      toggleBtn.setAttribute("aria-label", "Resume reading aloud");
      setSvgVisible(iconPlay, true);
      setSvgVisible(iconPause, false);
    } else {
      toggleLabel.textContent = "Read aloud";
      toggleBtn.setAttribute("aria-pressed", "false");
      toggleBtn.setAttribute("aria-label", "Read this news briefing aloud");
      setSvgVisible(iconPlay, true);
      setSvgVisible(iconPause, false);
    }

    if (!statusEl) return;
    if (active && state.segments[state.currentIndex]) {
      var prefix = state.paused ? "Paused · " : "Reading · ";
      statusEl.textContent = prefix + state.segments[state.currentIndex].label;
    } else {
      var totalStories = state.segments.filter(function (s) { return s.isStory; }).length;
      statusEl.textContent = "Ready · " + totalStories + " stories";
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
    // Workaround for Chromium pausing speechSynthesis after ~15s on some platforms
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
    try {
      synth.cancel();
    } catch (err) {
      // ignore cancellation quirks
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
      stopAll("Finished reading briefing");
      return;
    }

    var seg = state.segments[segIdx];
    if (chunkIdx >= seg.chunks.length) {
      // Small natural pause between stories/sections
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
      utt.lang = chosenVoice.lang || "en-GB";
    } else {
      utt.lang = "en-GB";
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
      // Skip problematic chunk cleanly instead of stalling the briefing
      speakSegmentChunk(segIdx, chunkIdx + 1, runId);
    };

    synth.speak(utt);
  }

  function startFrom(segIndex) {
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

  // Restore saved playback rate preference
  try {
    var savedRate = localStorage.getItem("briefing-rate");
    if (savedRate && rateSelect) {
      var hasOpt = false;
      for (var r = 0; r < rateSelect.options.length; r++) {
        if (rateSelect.options[r].value === savedRate) hasOpt = true;
      }
      if (hasOpt) rateSelect.value = savedRate;
    }
  } catch (err) {
    // ignore storage errors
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
        var idx = Math.max(0, state.currentIndex);
        startFrom(idx);
      }
    });
  }

  if (voiceSelect) {
    voiceSelect.addEventListener("change", function () {
      try {
        localStorage.setItem("briefing-voice-name", voiceSelect.value);
      } catch (err) {
        // ignore storage errors
      }
      if (state.speaking) {
        var idx = Math.max(0, state.currentIndex);
        startFrom(idx);
      }
    });
  }

  // Per-story quick-listen buttons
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

  // Cancel cleanly when leaving the page
  window.addEventListener("beforeunload", function () { stopAll(); });
  window.addEventListener("pagehide", function () { stopAll(); });

  // Initialize
  buildSegments();
  populateVoices();
  if (typeof synth.addEventListener === "function") {
    synth.addEventListener("voiceschanged", populateVoices);
  } else {
    synth.onvoiceschanged = populateVoices;
  }
  updateUI();
})();
