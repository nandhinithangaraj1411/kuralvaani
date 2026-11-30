/* KuralVaani front end.
 * Screen 1: pick a language (tap a card, or tap the mic and say "Hindi" / "Tamil" / "English").
 * Screen 2: speak → listen → send → repeat, locked to that one language.
 * The browser holds the conversation state; the server is stateless.
 * All speech (recognition + synthesis) happens here via the Web Speech API. */
(() => {
  "use strict";

  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const synth = window.speechSynthesis;
  const params = new URLSearchParams(location.search);
  const NO_SPEECH_MS = 5500;   // "no speech ~5s" → noinput
  const MAX_LISTEN_MS = 15000;
  const LANG_CODE = { hi: "hi-IN", ta: "ta-IN", en: "en-IN" };

  const UI = {
    hi: {
      name: "कुरलवाणी", you: "आप", heard: "आपने कहा:", lang: "हिंदी", change: "भाषा बदलें",
      idle: "बात करने के लिए बटन दबाइए", tap: "शुरू करने के लिए बटन दबाइए",
      listening: "सुन रही हूँ… बोलिए", thinking: "सोच रही हूँ…", speaking: "बोल रही हूँ…",
      again: "फिर से सुनिए", ticket: "आपका नंबर", micAria: "बोलने के लिए दबाइए",
      micBlocked: "माइक की अनुमति दीजिए", network: "इंटरनेट से जुड़िए, फिर बटन दबाइए",
      noVoice: "इस डिवाइस में हिंदी आवाज़ नहीं मिली — कृपया लिखा हुआ पढ़िए",
      report: "रिपोर्ट डाउनलोड करें",
      typePh: "यहाँ लिखिए…", server: "सर्वर से जुड़ नहीं पाए — फिर से बटन दबाइए",
    },
    ta: {
      name: "குரல்வாணி", you: "நீங்கள்", heard: "நீங்கள் சொன்னது:", lang: "தமிழ்", change: "மொழி மாற்று",
      idle: "பேச பொத்தானை அழுத்துங்கள்", tap: "தொடங்க பொத்தானை அழுத்துங்கள்",
      listening: "கேட்கிறேன்… பேசுங்கள்", thinking: "யோசிக்கிறேன்…", speaking: "பேசுகிறேன்…",
      again: "மீண்டும் கேளுங்கள்", ticket: "உங்கள் எண்", micAria: "பேச அழுத்துங்கள்",
      micBlocked: "மைக் அனுமதி கொடுங்கள்", network: "இணையத்துடன் இணைத்து, பொத்தானை அழுத்துங்கள்",
      noVoice: "இந்தச் சாதனத்தில் தமிழ் குரல் இல்லை — தயவுசெய்து எழுத்தைப் படியுங்கள்",
      report: "அறிக்கையைப் பதிவிறக்குங்கள்",
      typePh: "இங்கே எழுதுங்கள்…", server: "சர்வருடன் இணைக்க முடியவில்லை — மீண்டும் அழுத்துங்கள்",
    },
    en: {
      name: "KuralVaani", you: "You", heard: "You said:", lang: "English", change: "Change language",
      idle: "Press the button to talk", tap: "Press the button to start",
      listening: "Listening… please speak", thinking: "Thinking…", speaking: "Speaking…",
      again: "Say again", ticket: "Your number", micAria: "Press to talk",
      micBlocked: "Please allow the microphone", network: "Please connect to the internet, then press the button",
      noVoice: "No English voice on this device — please read the text",
      report: "Download report",
      typePh: "Type here…", server: "Could not reach the server — press the button again",
    },
  };
  // Picker-screen text: no language chosen yet, so show all three.
  const PICK = {
    idle: "बोलकर चुनिए · பேசித் தேர்ந்தெடுங்கள் · Tap the mic and say “Tamil”, “Hindi” or “English”",
    listening: "सुन रही हूँ · கேட்கிறேன் · Listening…",
    retry: "फिर से बोलिए · மீண்டும் சொல்லுங்கள் · Please say “Hindi”, “Tamil” or “English”",
    silent: "कुछ सुनाई नहीं दिया · எதுவும் கேட்கவில்லை · I didn't hear anything — tap and try again",
    noSR: "भाषा पर टैप कीजिए · மொழியைத் தொடுங்கள் · Tap a language",
    micBlocked: "माइक की अनुमति दीजिए · மைக் அனுமதி கொடுங்கள் · Please allow the microphone",
    network: "इंटरनेट से जुड़िए · இணையத்துடன் இணையுங்கள் · Please connect to the internet",
  };
  // Spoken language names, matched case-insensitively on an en-IN transcript.
  const LANG_NAMES = {
    hi: /\b(hindi|hindee|hindustani)\b|हिंदी|हिन्दी|இந்தி|ஹிந்தி/i,
    ta: /\b(tamil|tamizh|thamizh|tamizh|thamil|tamal)\b|தமிழ்|तमिल/i,
    en: /\b(english|inglish|angrezi|angreji)\b|अंग्रेज़ी|अंग्रेजी|ஆங்கிலம்/i,
  };

  const $ = (id) => document.getElementById(id);
  const el = {
    body: document.body, picker: $("picker"), assistant: $("assistant"),
    pickMic: $("pickMic"), pickStatus: $("pickStatus"), pickHeard: $("pickHeard"),
    cards: Array.from(document.querySelectorAll(".lang-card")),
    mic: $("mic"), captions: $("captions"), heard: $("heard"),
    status: $("status"), again: $("again"), againLabel: $("againLabel"),
    changeLang: $("changeLang"), langLabel: $("langLabel"), whoLabel: $("whoLabel"), brand: $("brandName"),
    ticket: $("ticket"), ticketLabel: $("ticketLabel"), ticketRef: $("ticketRef"),
    ticketTitle: $("ticketTitle"), notice: $("notice"), llm: $("llmBadge"),
    typeForm: $("typeForm"), typeInput: $("typeInput"),
    reportBtn: $("reportBtn"), reportLabel: $("reportLabel"), printReport: $("printReport"),
  };

  const S = {
    lang: null,             // locked language for the session: "hi" | "ta" | "en"
    convo: null,            // server-issued conversation state (sent back every turn)
    last: null,             // last server response (for "say again")
    ui: "idle",
    needsTap: false,
    speakToken: 0,
    rec: null,
    recToken: 0,
    busy: false,
  };

  const t = (key) => UI[S.lang || "en"][key];

  // ======================================================================
  // Screens
  // ======================================================================
  function showScreen(name) {
    el.body.dataset.screen = name;
    el.picker.hidden = name !== "picker";
    el.assistant.hidden = name !== "main";
    el.changeLang.hidden = name !== "main";
  }

  function refreshChrome() {
    const l = S.lang;
    el.body.dataset.lang = l || "";
    document.documentElement.lang = l || "en";
    if (l) {
      el.brand.textContent = UI[l].name;
      el.langLabel.textContent = `${UI[l].lang} · ${UI[l].change}`;
      el.changeLang.setAttribute("aria-label", UI[l].change);
      el.againLabel.textContent = t("again");
      el.reportLabel.textContent = t("report");
      el.typeInput.placeholder = t("typePh");
      el.mic.setAttribute("aria-label", t("micAria"));
    } else {
      el.brand.textContent = "KuralVaani";
    }
    setUI(S.ui);
  }

  function setUI(state) {
    S.ui = state;
    el.body.dataset.state = state;
    el.body.classList.toggle("needs-tap", S.needsTap && state === "idle");
    if (el.body.dataset.screen === "picker") {
      el.pickMic.setAttribute("aria-pressed", state === "listening" ? "true" : "false");
      return;
    }
    const key = state === "idle" ? (S.needsTap ? "tap" : "idle") : state;
    el.status.textContent = t(key);
    el.whoLabel.textContent = state === "listening" ? t("you") : t("name");
    el.mic.setAttribute("aria-pressed", state === "listening" ? "true" : "false");
  }

  function notice(key) {
    if (!key) { el.notice.hidden = true; return; }
    el.notice.textContent = t(key);
    el.notice.hidden = false;
  }

  // ======================================================================
  // Voices: one language per utterance, matching voice only
  // ======================================================================
  let voices = [];
  let voicesLogged = false;

  function loadVoices() {
    voices = synth ? synth.getVoices() : [];
    if (voices.length && !voicesLogged) {
      voicesLogged = true;
      console.log(`[KuralVaani] ${voices.length} speech-synthesis voices available on this device:`);
      console.table(voices.map((v) => ({ name: v.name, lang: v.lang, local: v.localService, default: v.default })));
      for (const l of Object.keys(LANG_CODE)) {
        const p = pickVoice(l);
        console.log(`[KuralVaani] ${LANG_CODE[l]} →`, p.voice ? `${p.voice.name} (${p.voice.lang})${p.exact ? "" : " [closest match]"}` : "NO VOICE INSTALLED (captions only)");
      }
    }
  }
  if (synth) {
    loadVoices();
    synth.addEventListener ? synth.addEventListener("voiceschanged", loadVoices) : (synth.onvoiceschanged = loadVoices);
  }

  // Voices load asynchronously in Chrome; wait briefly for them before the first utterance.
  function voicesReady() {
    if (!synth || voices.length) return Promise.resolve();
    return new Promise((resolve) => {
      const start = Date.now();
      const iv = setInterval(() => {
        loadVoices();
        if (voices.length || Date.now() - start > 2000) { clearInterval(iv); resolve(); }
      }, 100);
    });
  }

  /** Best voice for a language: exact locale (ta-IN) → same language, other region (ta-LK)
   *  → none. Never a different language's voice. */
  function pickVoice(lang) {
    const code = LANG_CODE[lang].toLowerCase();
    const norm = (v) => v.lang.replace("_", "-").toLowerCase();
    const rank = (list) =>
      list.find((v) => /google/i.test(v.name)) ||
      list.find((v) => /natural|online/i.test(v.name)) ||
      list.find((v) => v.localService) || list[0];
    const exact = voices.filter((v) => norm(v) === code);
    if (exact.length) return { voice: rank(exact), exact: true };
    const sameLang = voices.filter((v) => norm(v).split("-")[0] === lang);
    if (sameLang.length) return { voice: rank(sameLang), exact: false };
    return { voice: null, exact: false };
  }

  function splitSentences(text) {
    // Chrome cuts off long utterances; speak sentence by sentence.
    return text.split(/(?<=[।.?!])\s+/).filter(Boolean);
  }

  function speakOne(text, lang, voice, token) {
    return new Promise((resolve) => {
      if (!synth || token !== S.speakToken) return resolve();
      const u = new SpeechSynthesisUtterance(text);
      u.lang = LANG_CODE[lang];            // always the segment's own language
      if (voice) u.voice = voice;
      u.rate = 0.9;
      u.pitch = 1;
      let finished = false;
      const done = (blocked) => { if (!finished) { finished = true; clearTimeout(guard); resolve(blocked); } };
      // safety net: Chrome sometimes never fires onend
      const guard = setTimeout(() => done(), 2500 + text.length * 110);
      u.onend = () => done();
      u.onerror = (e) => done(e.error === "not-allowed");
      synth.speak(u);
    });
  }

  async function speakSegments(segments) {
    const token = ++S.speakToken;
    if (synth) synth.cancel();
    setUI("speaking");
    await voicesReady();
    for (let i = 0; i < segments.length; i++) {
      if (token !== S.speakToken) return false;
      const seg = segments[i];
      highlight(i);
      const { voice } = pickVoice(seg.lang);
      let reading = null;
      if (!voice) {
        // No voice for this language: still try with lang set (the browser may have an
        // online/OS voice it doesn't list), keep the big caption up long enough to read,
        // and say so on screen.
        console.warn(`[KuralVaani] No ${LANG_CODE[seg.lang]} voice installed — showing captions.`);
        notice("noVoice");
        reading = wait(Math.min(12000, 1500 + seg.text.length * 55), token);
      }
      for (const sentence of splitSentences(seg.text)) {
        const blocked = await speakOne(sentence, seg.lang, voice, token);
        if (blocked) { needTap(); return false; }
        if (token !== S.speakToken) return false;
      }
      if (reading) await reading;
    }
    allCaptionsOn();
    return token === S.speakToken;
  }

  function wait(ms, token) {
    // resolves after ms, or early if speech was interrupted
    const start = Date.now();
    return new Promise((r) => {
      const iv = setInterval(() => {
        if (token !== S.speakToken || Date.now() - start >= ms) { clearInterval(iv); r(); }
      }, 150);
    });
  }

  function stopSpeaking() {
    S.speakToken++;
    if (synth) synth.cancel();
  }

  // ======================================================================
  // Captions / ticket
  // ======================================================================
  function updateFade() {
    const c = el.captions;
    c.classList.toggle("scrolls", c.scrollHeight > c.clientHeight + 4);
    c.classList.toggle("at-end", c.scrollTop + c.clientHeight >= c.scrollHeight - 4);
  }
  el.captions.addEventListener("scroll", updateFade, { passive: true });
  window.addEventListener("resize", updateFade);

  function renderCaptions(segments) {
    el.captions.innerHTML = "";
    segments.forEach((seg, i) => {
      const p = document.createElement("p");
      p.className = "cap";
      p.lang = seg.lang;
      p.dataset.i = i;
      p.textContent = seg.text;
      p.style.animationDelay = `${Math.min(i, 4) * 70}ms`;
      el.captions.appendChild(p);
    });
    el.captions.scrollTop = 0;
    requestAnimationFrame(updateFade);
  }
  function highlight(i) {
    el.captions.querySelectorAll(".cap").forEach((p) => {
      p.classList.toggle("now", Number(p.dataset.i) === i);
    });
    const cur = el.captions.querySelector(`.cap[data-i="${i}"]`);
    if (cur) cur.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }
  function allCaptionsOn() {
    el.captions.querySelectorAll(".cap").forEach((p) => p.classList.add("done-all"));
  }
  function showHeard(text) {
    if (!text) { el.heard.hidden = true; return; }
    el.heard.innerHTML = "";
    const b = document.createElement("b");
    b.textContent = t("heard");
    el.heard.append(b, document.createTextNode(text));
    el.heard.hidden = false;
  }
  function showTicket(ticket) {
    if (!ticket) return;
    el.ticketLabel.textContent = t("ticket");
    el.ticketRef.textContent = ticket.ref.replace(/(\d{3})(\d{3})/, "$1 $2");
    el.ticketTitle.textContent = ticket.title || "";
    el.ticket.hidden = false;
    el.ticket.style.animation = "none"; void el.ticket.offsetWidth; el.ticket.style.animation = "";
  }

  // ======================================================================
  // Session report → browser print → "Save as PDF"
  // (Chrome shapes Tamil/Devanagari correctly; no PDF library needed.)
  // ======================================================================
  function node(tag, cls, text, lang) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    if (lang) n.lang = lang;
    return n;
  }

  function renderReport(r) {
    const L = r.lang;
    const two = L !== "en";
    const root = el.printReport;
    root.innerHTML = "";
    root.lang = L;

    const head = node("header", "pr-head");
    head.append(node("h1", "pr-title", r.title, "en"));
    if (two) head.append(node("p", "pr-sub", r.title_local, L));
    root.append(head);

    const meta = node("dl", "pr-meta");
    r.header.forEach((h) => {
      const row = node("div", "pr-meta-row");
      row.append(node("dt", null, two ? `${h.label[L]} · ${h.label.en}` : h.label.en));
      const v = h.value[L] === h.value.en ? h.value.en : `${h.value[L]} · ${h.value.en}`;
      row.append(node("dd", null, v));
      meta.append(row);
    });
    root.append(meta);

    const list = node("section", "pr-items");
    r.items.forEach((it) => {
      const item = node("div", "pr-item");
      const lab = node("h2", "pr-label");
      lab.append(node("span", null, it.label[L], L));
      if (two) lab.append(node("span", "pr-label-en", it.label.en, "en"));
      item.append(lab);
      item.append(node("p", "pr-val", it.value[L], L));
      if (two) item.append(node("p", "pr-val pr-en", it.value.en, "en"));
      list.append(item);
    });
    root.append(list);

    const foot = node("footer", "pr-foot");
    if (two) foot.append(node("p", null, r.footer[L], L));
    foot.append(node("p", null, r.footer.en, "en"));
    root.append(foot);
  }

  function printReport(r) {
    renderReport(r);
    const title = document.title;
    document.title = `KuralVaani-Session-Report-${r.date_iso}`;  // default PDF file name
    try { window.print(); } finally { document.title = title; }
  }

  function onReport() {
    if (!S.lang || S.busy) return;
    stopListening(true);
    stopSpeaking();
    S.needsTap = false;
    send({ event: "report", lang: S.lang });
  }

  // ======================================================================
  // Language picker
  // ======================================================================
  function matchLanguage(transcripts) {
    for (const text of transcripts) {
      const found = Object.keys(LANG_NAMES).filter((l) => LANG_NAMES[l].test(text));
      if (found.length === 1) return found[0];
    }
    return null;
  }

  function pickStatus(msg) { el.pickStatus.textContent = msg; }

  function pickHeard(text) {
    el.pickHeard.textContent = text ? `“${text}”` : "";
    el.pickHeard.hidden = !text;
  }

  function listenForLanguage() {
    if (!SR) return pickStatus(PICK.noSR);
    if (S.ui === "listening") { stopListening(false); return; }
    stopListening(true);
    const token = ++S.recToken;
    const rec = new SR();
    S.rec = rec;
    rec.lang = "en-IN";                 // no language chosen yet
    rec.interimResults = true;
    rec.maxAlternatives = 5;
    rec.continuous = false;

    let heard = false, sent = false, last = "";
    const finish = (lang, msg) => {
      if (sent || token !== S.recToken) return;
      sent = true;
      clearTimeout(silence);
      try { rec.abort(); } catch (_) {}
      S.rec = null;
      setUI("idle");
      if (lang) return chooseLanguage(lang);
      pickStatus(msg);
    };
    const silence = setTimeout(() => { if (!heard) finish(null, PICK.silent); }, NO_SPEECH_MS + 500);

    rec.onspeechstart = () => { heard = true; };
    rec.onresult = (e) => {
      heard = true;
      const all = [];
      for (let i = e.resultIndex; i < e.results.length; i++) {
        for (const alt of Array.from(e.results[i])) all.push(alt.transcript.trim());
      }
      last = all[0] || last;
      pickHeard(last);
      const lang = matchLanguage(all);
      if (lang) finish(lang);           // match early, even on an interim result
    };
    rec.onerror = (e) => {
      if (token !== S.recToken) return;
      if (e.error === "not-allowed" || e.error === "service-not-allowed") return finish(null, PICK.micBlocked);
      if (e.error === "network") return finish(null, PICK.network);
      if (e.error === "no-speech") return finish(null, PICK.silent);
    };
    rec.onend = () => finish(null, last ? PICK.retry : PICK.silent);

    try {
      rec.start();
      pickHeard("");
      pickStatus(PICK.listening);
      setUI("listening");
    } catch (_) {
      finish(null, PICK.retry);
    }
  }

  function chooseLanguage(lang) {
    if (!LANG_CODE[lang]) return;
    stopListening(true);
    stopSpeaking();
    el.cards.forEach((c) => c.classList.toggle("chosen", c.dataset.lang === lang));
    S.lang = lang;
    S.convo = null;
    S.last = null;
    S.needsTap = false;
    const v = pickVoice(lang);
    console.log(`[KuralVaani] Language locked: ${LANG_CODE[lang]}; recognition ${LANG_CODE[lang]}; voice:`,
      v.voice ? `${v.voice.name} (${v.voice.lang})` : "none installed (captions only)");
    // brief pause so the chosen card visibly lights up
    setTimeout(() => {
      el.captions.innerHTML = "";
      showHeard("");
      el.ticket.hidden = true;
      el.again.disabled = true;
      notice(null);
      showScreen("main");
      refreshChrome();
      send({ event: "start", lang });
    }, 280);
  }

  function backToPicker(initial) {
    stopListening(true);
    stopSpeaking();
    S.lang = null;
    S.convo = null;
    S.last = null;
    S.needsTap = false;
    el.cards.forEach((c) => c.classList.remove("chosen"));
    notice(null);
    pickHeard("");
    pickStatus(SR ? PICK.idle : PICK.noSR);
    showScreen("picker");
    refreshChrome();
    setUI("idle");
    if (!initial) el.cards[0].focus();
  }

  // ======================================================================
  // Main conversation: recognition locked to the chosen language
  // ======================================================================
  function startListening() {
    stopSpeaking();
    if (!SR) { setUI("idle"); el.typeInput.focus(); return; }
    stopListening(true);
    const token = ++S.recToken;
    const rec = new SR();
    S.rec = rec;
    rec.lang = LANG_CODE[S.lang];
    rec.interimResults = true;
    rec.maxAlternatives = 3;
    rec.continuous = false;

    let heardSomething = false;
    let finalAlts = null;
    let interim = "";
    let sent = false;

    const finish = (payload) => {
      if (sent || token !== S.recToken) return;
      sent = true;
      clearTimeout(silenceTimer);
      clearTimeout(maxTimer);
      try { rec.abort(); } catch (_) {}
      S.rec = null;
      if (payload) send(payload);
    };

    const silenceTimer = setTimeout(() => {
      if (!heardSomething) finish({ event: "noinput" });
    }, NO_SPEECH_MS);
    const maxTimer = setTimeout(() => { try { rec.stop(); } catch (_) {} }, MAX_LISTEN_MS);

    rec.onspeechstart = () => { heardSomething = true; };
    rec.onresult = (e) => {
      heardSomething = true;
      interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i];
        if (r.isFinal) {
          finalAlts = Array.from(r).map((a) => ({ text: a.transcript.trim(), confidence: a.confidence }));
        } else {
          interim += r[0].transcript;
        }
      }
      showHeard(finalAlts ? finalAlts[0].text : interim.trim());
    };
    rec.onerror = (e) => {
      if (token !== S.recToken) return;
      if (e.error === "no-speech") return finish({ event: "noinput" });
      if (e.error === "not-allowed" || e.error === "service-not-allowed") {
        notice("micBlocked"); finish(null); return setUI("idle");
      }
      if (e.error === "network") { notice("network"); finish(null); return setUI("idle"); }
      if (e.error === "aborted") return;
      finish({ event: "noinput" });
    };
    rec.onend = () => {
      if (token !== S.recToken || sent) return;
      if (finalAlts && finalAlts[0].text) {
        finish({
          event: "utterance",
          text: finalAlts[0].text,
          alternatives: finalAlts.slice(1).map((a) => a.text).filter(Boolean),
          confidence: finalAlts[0].confidence || null,
        });
      } else if (interim.trim()) {
        finish({ event: "utterance", text: interim.trim(), confidence: null });
      } else {
        finish({ event: "noinput" });
      }
    };

    try {
      rec.start();
      showHeard("");
      setUI("listening");
    } catch (_) {
      finish(null);
      setUI("idle");
    }
  }

  function stopListening(silent) {
    if (!S.rec) return;
    if (silent) S.recToken++;      // ignore anything the old recogniser still reports
    try { silent ? S.rec.abort() : S.rec.stop(); } catch (_) {}
    if (silent) S.rec = null;
  }

  // ---------- server round trip ----------
  async function send(payload) {
    if (S.busy) return;
    S.busy = true;
    setUI("thinking");
    let resp;
    try {
      const r = await fetch("/api/converse", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...payload, state: S.convo }),
      });
      if (!r.ok) throw new Error(r.status);
      resp = await r.json();
    } catch (_) {
      S.busy = false;
      notice("server");
      setUI("idle");
      return;
    }
    S.busy = false;
    if (!S.lang) return;            // user went back to the picker meanwhile
    await handle(resp);
  }

  async function handle(resp) {
    S.convo = resp.state;
    S.last = resp;
    refreshChrome();
    renderCaptions(resp.segments);
    el.again.disabled = false;
    if (resp.ticket) showTicket(resp.ticket);
    await speakThenListen(resp);
  }

  async function speakThenListen(resp) {
    const finished = await speakSegments(resp.segments);
    if (resp.report && !resp.printed) {   // print once, after the "report is ready" line
      resp.printed = true;
      printReport(resp.report);
    }
    if (!finished) return;          // interrupted (tap, replay) or blocked
    if (resp.listen) startListening();
    else setUI("idle");
  }

  function needTap() {
    S.needsTap = true;
    allCaptionsOn();
    setUI("idle");
  }

  // ---------- user actions ----------
  function onMic() {
    if (S.needsTap) {               // audio was blocked: this tap unlocks it
      S.needsTap = false;
      if (S.last) return speakThenListen(S.last);
    }
    if (S.ui === "listening") return stopListening(false);   // finish now, send what we have
    if (S.ui === "thinking") return;
    if (S.ui === "speaking") { stopSpeaking(); allCaptionsOn(); return startListening(); }
    if (S.convo && S.convo.step === "end") return send({ event: "restart" });
    if (!S.convo) return send({ event: "start", lang: S.lang });
    startListening();
  }

  function onAgain() {
    if (!S.last) return;
    S.needsTap = false;
    stopListening(true);
    renderCaptions(S.last.segments);
    speakThenListen(S.last);
  }

  el.cards.forEach((c) => c.addEventListener("click", () => chooseLanguage(c.dataset.lang)));
  el.pickMic.addEventListener("click", listenForLanguage);
  el.mic.addEventListener("click", onMic);
  el.again.addEventListener("click", onAgain);
  el.reportBtn.addEventListener("click", onReport);
  el.changeLang.addEventListener("click", () => backToPicker());

  // Keyboard: buttons work with Tab + Enter/Space. Space elsewhere = mic, R = say again.
  document.addEventListener("keydown", (e) => {
    if (e.target === el.typeInput || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.target instanceof HTMLButtonElement) return;
    const onPicker = el.body.dataset.screen === "picker";
    if (e.code === "Space") { e.preventDefault(); onPicker ? listenForLanguage() : onMic(); }
    else if (!onPicker && (e.key === "r" || e.key === "R")) { e.preventDefault(); onAgain(); }
  });

  // Typed fallback: for browsers without SpeechRecognition, or ?type=1 for testing.
  if (!SR || params.has("type")) el.typeForm.hidden = false;
  el.typeForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const text = el.typeInput.value.trim();
    if (!text || !S.convo) return;
    el.typeInput.value = "";
    stopListening(true);
    stopSpeaking();
    S.needsTap = false;
    showHeard(text);
    send({ event: "utterance", text, confidence: 1 });
  });

  // LLM seam status (never required)
  fetch("/api/config").then((r) => r.json()).then((c) => {
    el.llm.textContent = `LLM: ${c.llm}`;
  }).catch(() => { el.llm.textContent = "LLM: key not set"; });

  // ---------- go: start on the language picker ----------
  backToPicker(true);
  if (params.has("lang") && LANG_CODE[params.get("lang")]) chooseLanguage(params.get("lang"));
})();
