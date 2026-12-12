"use strict";
/* Commit Composer gallery + player (vanilla JS, no external resources).
 *
 * Data: ../compositions/index.json lists compositions; each entry's
 * json/midi/wav/poster paths are relative to compositions/. The player
 * fetches the selected composition JSON and replays its events with
 * WebAudio oscillators — sine + 2 harmonics under an exponential decay
 * envelope, approximating composer/wav.py (same partial weights 1/.5/.25
 * normalised by 1.75, exp(-3t) decay, 5 ms attack, velocity/127 gain).
 */

var INDEX_URL = "../compositions/index.json";
var COMPOSITIONS_BASE = "../compositions/";

var els = {};
[
  "gallery-status", "loading-state", "empty-state", "error-state",
  "error-detail", "retry-button", "composition-list", "player",
  "player-heading", "player-meta", "poster", "playhead", "play-button",
  "pause-button", "stop-button", "seek", "time-readout", "player-status",
  "event-readout", "download-midi", "download-wav", "download-poster",
  "download-json"
].forEach(function (id) {
  els[id.replace(/-([a-z])/g, function (_, c) { return c.toUpperCase(); })] =
    document.getElementById(id);
});

var state = {
  entries: [],
  compositions: {}, // id -> fetched composition JSON
  selectedId: null,
  composition: null,
  audioCtx: null,
  master: null,
  nodes: [],        // scheduled oscillator/gain nodes for the current run
  playing: false,
  startedAtCtxTime: 0,
  startBeat: 0,     // beat offset the current run started from
  pausedBeat: 0,
  rafId: null,
  lastEventIndex: -1
};

function escapeHtml(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function assetUrl(path) {
  // Index paths are relative to compositions/; never follow absolute URLs.
  var clean = String(path || "").replace(/^\.?\//, "");
  return COMPOSITIONS_BASE + clean;
}

function secondsPerBeat(comp) {
  var tempo = Number(comp && comp.tempo_bpm) || 96;
  return 60 / tempo;
}

function totalSeconds(comp) {
  return (Number(comp && comp.total_beats) || 0) * secondsPerBeat(comp);
}

function formatTime(seconds) {
  seconds = Math.max(0, Math.floor(seconds || 0));
  var m = Math.floor(seconds / 60);
  var s = seconds % 60;
  return m + ":" + (s < 10 ? "0" : "") + s;
}

function datePart(value) {
  return value ? String(value).slice(0, 10) : "";
}

function setGalleryStatus(text) { els.galleryStatus.textContent = text; }
function setPlayerStatus(text) { els.playerStatus.textContent = "Status: " + text; }

/* ---------------- Gallery ---------------- */

function showOnly(which) {
  els.loadingState.hidden = which !== "loading";
  els.emptyState.hidden = which !== "empty";
  els.errorState.hidden = which !== "error";
}

function loadGallery() {
  showOnly("loading");
  setGalleryStatus("Loading compositions…");
  fetch(INDEX_URL)
    .then(function (response) {
      if (!response.ok) {
        throw new Error("index request failed with HTTP " + response.status);
      }
      return response.json();
    })
    .then(function (index) {
      var entries = (index && index.compositions) || [];
      state.entries = entries;
      if (!entries.length) {
        showOnly("empty");
        setGalleryStatus("Loaded. No compositions in the gallery yet.");
        els.compositionList.innerHTML = "";
        return;
      }
      showOnly("none");
      setGalleryStatus(
        "Loaded " + entries.length +
        (entries.length === 1 ? " composition." : " compositions."));
      renderCards(entries);
      enrichCards(entries);
    })
    .catch(function (err) {
      showOnly("error");
      els.errorDetail.textContent =
        "The composition index (" + INDEX_URL + ") could not be loaded: " +
        (err && err.message ? err.message : err) +
        ". Check that the compositions have been generated, then retry.";
      setGalleryStatus("Error: the gallery failed to load.");
    });
}

function statRow(label, value) {
  return "<dt>" + escapeHtml(label) + "</dt><dd>" + escapeHtml(value) + "</dd>";
}

function renderCards(entries) {
  els.compositionList.innerHTML = entries.map(function (entry) {
    var duration = formatTime(
      (Number(entry.total_beats) || 0) * 60 / (Number(entry.tempo_bpm) || 96));
    return (
      '<li class="card" data-id="' + escapeHtml(entry.id) + '">' +
      "<h3>" + escapeHtml(entry.title || entry.id) + "</h3>" +
      '<p class="repo">' + escapeHtml(entry.repo || "") + "</p>" +
      "<dl>" +
      statRow("Commits", entry.commits) +
      statRow("Merges", entry.merges) +
      statRow("Length", entry.total_beats + " beats · " + duration) +
      statRow("Tempo", entry.tempo_bpm + " BPM") +
      '<div class="card-extra" data-extra="' + escapeHtml(entry.id) + '"></div>' +
      "</dl>" +
      '<p class="selected-label" data-selected-label="' + escapeHtml(entry.id) +
      '" hidden>Selected in player below</p>' +
      '<button type="button" data-select="' + escapeHtml(entry.id) +
      '" aria-label="Load ' + escapeHtml(entry.title || entry.id) +
      ' in the player">Load in player</button>' +
      "</li>"
    );
  }).join("");
  Array.prototype.forEach.call(
    els.compositionList.querySelectorAll("[data-select]"),
    function (button) {
      button.addEventListener("click", function () {
        selectComposition(button.getAttribute("data-select"));
      });
    });
}

/* Languages + date range live in each composition JSON, not the index;
   fetch them to label cards with the real data. Failures are non-fatal:
   the card keeps its index stats and says the detail is unavailable. */
function enrichCards(entries) {
  entries.forEach(function (entry) {
    fetchComposition(entry).then(function (comp) {
      var slot = els.compositionList.querySelector(
        '[data-extra="' + cssEscape(entry.id) + '"]');
      if (!slot) return;
      var gen = comp.generated_from || {};
      var languages = Object.keys(gen.languages || {})
        .sort(function (a, b) { return gen.languages[b] - gen.languages[a]; })
        .map(function (name) { return name + " (" + gen.languages[name] + ")"; })
        .join(", ");
      var range = datePart(gen.first_commit) && datePart(gen.last_commit)
        ? datePart(gen.first_commit) + " to " + datePart(gen.last_commit)
        : "";
      slot.innerHTML =
        (languages ? statRow("Languages", languages) : "") +
        (range ? statRow("Commit dates", range) : "") +
        (gen.truncated
          ? statRow("Note", "capped at " + gen.limit + " most recent commits")
          : "");
    }).catch(function () {
      var slot = els.compositionList.querySelector(
        '[data-extra="' + cssEscape(entry.id) + '"]');
      if (slot) slot.innerHTML = statRow("Detail", "unavailable (JSON failed to load)");
    });
  });
}

function cssEscape(value) {
  return String(value).replace(/["\\]/g, "\\$&");
}

function fetchComposition(entry) {
  if (state.compositions[entry.id]) {
    return Promise.resolve(state.compositions[entry.id]);
  }
  return fetch(assetUrl(entry.json)).then(function (response) {
    if (!response.ok) {
      throw new Error("composition request failed with HTTP " + response.status);
    }
    return response.json();
  }).then(function (comp) {
    state.compositions[entry.id] = comp;
    return comp;
  });
}

/* ---------------- Player ---------------- */

function selectComposition(id) {
  var entry = state.entries.filter(function (e) { return e.id === id; })[0];
  if (!entry) return;
  stopPlayback();
  state.selectedId = id;
  Array.prototype.forEach.call(
    els.compositionList.querySelectorAll(".card"),
    function (card) {
      var isSelected = card.getAttribute("data-id") === id;
      card.classList.toggle("selected", isSelected);
      var label = card.querySelector("[data-selected-label]");
      if (label) label.hidden = !isSelected;
    });

  els.player.hidden = false;
  els.playerHeading.textContent = "Player — " + (entry.title || entry.id);
  els.playerMeta.textContent = "Loading composition data…";
  setPlayerStatus("loading " + (entry.title || entry.id) + ".");
  els.poster.src = assetUrl(entry.poster);
  els.downloadMidi.href = assetUrl(entry.midi);
  els.downloadWav.href = assetUrl(entry.wav);
  els.downloadPoster.href = assetUrl(entry.poster);
  els.downloadJson.href = assetUrl(entry.json);

  fetchComposition(entry).then(function (comp) {
    if (state.selectedId !== id) return; // a newer selection won
    state.composition = comp;
    state.pausedBeat = 0;
    var gen = comp.generated_from || {};
    els.playerMeta.textContent =
      (comp.repo || entry.repo) + " · " + gen.commits + " commits · " +
      gen.merges + " merges · " + comp.total_beats + " beats at " +
      comp.tempo_bpm + " BPM (" + formatTime(totalSeconds(comp)) + ")" +
      (datePart(gen.first_commit)
        ? " · " + datePart(gen.first_commit) + " to " + datePart(gen.last_commit)
        : "");
    els.playButton.disabled = false;
    updateProgress(0);
    setPlayerStatus("ready. Press Play.");
    els.eventReadout.textContent =
      "Nothing playing yet. Press Play and the real commit behind each " +
      "note will be named here.";
  }).catch(function (err) {
    if (state.selectedId !== id) return;
    state.composition = null;
    els.playButton.disabled = true;
    els.playerMeta.textContent = "Composition data failed to load.";
    setPlayerStatus("error loading composition: " +
      (err && err.message ? err.message : err));
  });
}

function ensureAudio() {
  if (!state.audioCtx) {
    var Ctor = window.AudioContext || window.webkitAudioContext;
    state.audioCtx = new Ctor();
    state.master = state.audioCtx.createGain();
    state.master.gain.value = 0.9;
    state.master.connect(state.audioCtx.destination);
  }
  if (state.audioCtx.state === "suspended") state.audioCtx.resume();
  return state.audioCtx;
}

function midiFrequency(midi) {
  return 440 * Math.pow(2, (midi - 69) / 12);
}

/* One note: sine fundamental + 2 harmonics, exponential decay — the same
   recipe as the WAV renderer, so browser playback approximates the file. */
function scheduleNote(ctx, midi, startTime, durationSec, velocity) {
  var gain = ctx.createGain();
  var amplitude = Math.max(0, Math.min(1, velocity / 127)) / 1.75;
  var attack = 0.005;
  gain.gain.setValueAtTime(0, startTime);
  gain.gain.linearRampToValueAtTime(amplitude, startTime + attack);
  // exp(-3t) decay across the note, floored to avoid exponentialRamp to 0.
  gain.gain.exponentialRampToValueAtTime(
    Math.max(amplitude * Math.exp(-3), 0.0001), startTime + durationSec);
  gain.gain.setValueAtTime(0, startTime + durationSec + 0.02);
  gain.connect(state.master);
  [[1, 1], [2, 0.5], [3, 0.25]].forEach(function (partial) {
    var osc = ctx.createOscillator();
    osc.type = "sine";
    osc.frequency.value = midiFrequency(midi) * partial[0];
    var partialGain = ctx.createGain();
    partialGain.gain.value = partial[1];
    osc.connect(partialGain);
    partialGain.connect(gain);
    osc.start(startTime);
    osc.stop(startTime + durationSec + 0.05);
    state.nodes.push(osc);
  });
  state.nodes.push(gain);
}

function currentBeat() {
  if (!state.composition) return 0;
  if (!state.playing) return state.pausedBeat;
  var elapsed = state.audioCtx.currentTime - state.startedAtCtxTime;
  return state.startBeat + elapsed / secondsPerBeat(state.composition);
}

function play(fromBeat) {
  var comp = state.composition;
  if (!comp) return;
  var ctx = ensureAudio();
  cancelScheduled();
  var spb = secondsPerBeat(comp);
  var startAt = ctx.currentTime + 0.06;
  state.startBeat = fromBeat;
  state.startedAtCtxTime = startAt;
  (comp.events || []).forEach(function (event) {
    var eventEnd = event.t_beats + event.dur_beats;
    if (eventEnd <= fromBeat) return;
    var offsetBeats = Math.max(0, event.t_beats - fromBeat);
    var remainingBeats = eventEnd - Math.max(fromBeat, event.t_beats);
    (event.midi || []).forEach(function (midi) {
      scheduleNote(ctx, midi, startAt + offsetBeats * spb,
        remainingBeats * spb, event.velocity);
    });
  });
  state.playing = true;
  state.lastEventIndex = -1;
  els.playButton.disabled = true;
  els.pauseButton.disabled = false;
  els.stopButton.disabled = false;
  els.playhead.hidden = false;
  setPlayerStatus("playing.");
  tick();
}

function cancelScheduled() {
  state.nodes.forEach(function (node) {
    try { if (node.stop) node.stop(); } catch (e) { /* already stopped */ }
    try { node.disconnect(); } catch (e) { /* already disconnected */ }
  });
  state.nodes = [];
  if (state.rafId) cancelAnimationFrame(state.rafId);
  state.rafId = null;
}

function pausePlayback() {
  if (!state.playing) return;
  state.pausedBeat = Math.min(currentBeat(), state.composition.total_beats);
  state.playing = false;
  cancelScheduled();
  els.playButton.disabled = false;
  els.pauseButton.disabled = true;
  setPlayerStatus("paused at " +
    formatTime(state.pausedBeat * secondsPerBeat(state.composition)) + ".");
  updateProgress(state.pausedBeat);
}

function stopPlayback() {
  state.playing = false;
  state.pausedBeat = 0;
  state.lastEventIndex = -1;
  cancelScheduled();
  els.playButton.disabled = !state.composition;
  els.pauseButton.disabled = true;
  els.stopButton.disabled = true;
  els.playhead.hidden = true;
  if (state.composition) updateProgress(0);
}

function finishPlayback() {
  state.playing = false;
  state.pausedBeat = 0;
  cancelScheduled();
  els.playButton.disabled = false;
  els.pauseButton.disabled = true;
  els.stopButton.disabled = true;
  updateProgress(state.composition.total_beats);
  setPlayerStatus("finished. Press Play to hear it again.");
}

function updateProgress(beat) {
  var comp = state.composition;
  if (!comp) return;
  var fraction = comp.total_beats > 0
    ? Math.max(0, Math.min(1, beat / comp.total_beats)) : 0;
  // Poster plot area spans x=70..1150 of its 1200 width (composer/poster.py),
  // so map the beat fraction into that inset rather than the full image.
  els.playhead.style.left = ((70 + fraction * 1080) / 1200 * 100) + "%";
  els.seek.value = String(Math.round(fraction * 1000));
  els.timeReadout.textContent =
    formatTime(beat * secondsPerBeat(comp)) + " / " +
    formatTime(totalSeconds(comp));
}

function describeEvent(event) {
  var commit = event.commit || {};
  return (
    '<span class="kind">' +
    escapeHtml(event.kind === "merge" ? "Merge commit (chord)" : "Commit") +
    "</span> · " + escapeHtml(event.language || "Unknown") +
    ' · <span class="sha">' + escapeHtml(commit.sha || "") + "</span>" +
    " · " + escapeHtml(datePart(commit.date)) +
    "<br>" + escapeHtml(commit.message || "(no message)")
  );
}

function tick() {
  if (!state.playing) return;
  var comp = state.composition;
  var beat = currentBeat();
  if (beat >= comp.total_beats) { finishPlayback(); return; }
  updateProgress(beat);
  // Sounding event = latest event that has started.
  var events = comp.events || [];
  var index = -1;
  for (var i = 0; i < events.length; i++) {
    if (events[i].t_beats <= beat) index = i; else break;
  }
  if (index !== state.lastEventIndex && index >= 0) {
    state.lastEventIndex = index;
    els.eventReadout.innerHTML = describeEvent(events[index]);
  }
  state.rafId = requestAnimationFrame(tick);
}

els.playButton.addEventListener("click", function () {
  play(state.pausedBeat >= (state.composition || {}).total_beats
    ? 0 : state.pausedBeat);
});
els.pauseButton.addEventListener("click", pausePlayback);
els.stopButton.addEventListener("click", function () {
  stopPlayback();
  setPlayerStatus("stopped. Press Play to start from the beginning.");
  els.eventReadout.textContent =
    "Stopped. Press Play and the real commit behind each note will be named here.";
});
els.seek.addEventListener("input", function () {
  if (!state.composition) return;
  var beat = (Number(els.seek.value) / 1000) * state.composition.total_beats;
  if (state.playing) {
    play(beat);
  } else {
    state.pausedBeat = beat;
    els.playhead.hidden = false;
    updateProgress(beat);
    setPlayerStatus("position set to " +
      formatTime(beat * secondsPerBeat(state.composition)) + ". Press Play.");
  }
});
els.retryButton.addEventListener("click", loadGallery);

loadGallery();
