/* KuralVaani front end.
 * Screen 1: pick a language (tap a card, or tap the mic and say "Hindi" / "Tamil" / "English").
 * Screen 2: home hub. Speak, or tap a card to open that feature directly.
 * Screen 3: speak → listen → send → repeat, locked to that one language.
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
      home: "होम", restart: "फिर से शुरू करें",
      cards: { pension: "पेंशन की स्थिति", eligibility: "मुझे क्या मदद मिलेगी", file_complaint: "शिकायत दर्ज करें", track_status: "शिकायत की स्थिति" },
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
      home: "முகப்பு", restart: "மீண்டும் தொடங்கு",
      cards: { pension: "ஓய்வூதிய நிலை", eligibility: "எனக்கு என்ன உதவி கிடைக்கும்", file_complaint: "புகார் பதிவு செய்ய", track_status: "புகார் நிலை" },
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
      home: "Home", restart: "Start again",
      cards: { pension: "Pension status", eligibility: "What help can I get", file_complaint: "File a complaint", track_status: "Check a complaint" },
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
  // Spoken language names, matched loosely (substring, any case) in every script: which spelling
  // arrives depends on the recogniser, e.g. "English" is इंग्लिश in hi-IN and இங்கிலீஷ் in ta-IN.
  const LANG_NAMES = {
    hi: /hindi|hindee|hindustani|हिंदी|हिन्दी|இந்தி(?!ய)|ஹிந்தி/i,
    ta: /tamil|tami[zl]h|thami[zl]|tamal|தமிழ்|தமிழ|तमिल|तमिळ|तामिल/i,
    en: /english|inglish|angre[zj]i|aangilam|इंग्लिश|इंग्लीश|अंग्रेज|ஆங்கில|இங்கிலீஷ்|இங்கிலிஷ்/i,
  };
  // No language is chosen yet, so nothing is locked: en-IN first, then the others after a miss.
  const PICK_RECOGNISERS = ["en-IN", "hi-IN", "ta-IN"];
  const PICK_REPROMPT = "Please say Hindi, Tamil, or English.";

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
    typeForms: [$("typeForm"), $("hubTypeForm")], typeInput: $("typeInput"),
    reportBtn: $("reportBtn"), reportLabel: $("reportLabel"), printReport: $("printReport"), resultCard: $("resultCard"),
    landing: $("landing"), landingStart: $("landingStart"),
    splash: $("splash"), splashBtn: $("splashBtn"),
    homeBtn: $("homeBtn"), homeLabel: $("homeLabel"),
    hub: $("hub"), hubTitle: $("hubTitle"), hubMic: $("hubMic"), hubStatus: $("hubStatus"),
    hubPrompt: $("hubPrompt"), hubHeard: $("hubHeard"),
    hubCards: Array.from(document.querySelectorAll(".hub-card")),
    intro: $("intro"), introSr: $("introSr"), introHead: $("introHead"), introLead: $("introLead"),
    introList: $("introList"), introSkip: $("introSkip"), introSkipLabel: $("introSkipLabel"),
    introStart: $("introStart"), introStartLabel: $("introStartLabel"),
  };

  // Onboarding intro, typed out in the chosen language.
  const INTRO = {
    hi: {
      head: "मैं कुरलवाणी हूँ, आपकी सरकारी सेवा की आवाज़ सहायक।",
      lead: "मैं आपके लिए यह कर सकती हूँ:",
      items: [
        "आपकी पेंशन की स्थिति और उसके रुकने की वजह बताना",
        "कितना पैसा दांव पर है और आख़िरी तारीख़ क्या है, बताना",
        "आपकी जीवन प्रमाण पत्र की अर्ज़ी दर्ज करना",
        "आपका सबसे नज़दीकी सरकारी दफ़्तर ढूँढना",
        "आपको कौन सी कल्याण योजनाएँ मिल सकती हैं, बताना",
        "आपकी भाषा और अंग्रेज़ी में छापने लायक रिपोर्ट देना",
      ],
      skip: "छोड़ें", start: "शुरू करें",
    },
    ta: {
      head: "நான் குரல்வாணி, உங்கள் அரசு சேவை குரல் உதவியாளர்.",
      lead: "நான் உங்களுக்குச் செய்யக்கூடியவை:",
      items: [
        "உங்கள் ஓய்வூதிய நிலையையும், அது நின்ற காரணத்தையும் சொல்வேன்",
        "நிலுவைத் தொகையையும் கடைசி தேதியையும் சொல்வேன்",
        "உங்கள் வாழ்நாள் சான்றிதழ் விண்ணப்பத்தைப் பதிவு செய்வேன்",
        "அருகிலுள்ள அரசு அலுவலகத்தைக் கண்டுபிடிப்பேன்",
        "நீங்கள் பெறக்கூடிய நலத்திட்டங்களைச் சொல்வேன்",
        "உங்கள் மொழியிலும் ஆங்கிலத்திலும் அச்சிடக்கூடிய அறிக்கை தருவேன்",
      ],
      skip: "தவிர்", start: "தொடங்குவோம்",
    },
    en: {
      head: "I am KuralVaani, your government service voice helper.",
      lead: "Here is what I can do for you:",
      items: [
        "Check your pension status and why it stopped",
        "Tell you the money at stake and the deadline",
        "File your life-certificate request for you",
        "Find your nearest government office",
        "Tell you which welfare schemes you can claim",
        "Give you a printable report in your language and English",
      ],
      skip: "Skip", start: "Let's start",
    },
  };
  const REDUCED_MOTION = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const LEAVE_MS = REDUCED_MOTION ? 0 : 240;
  const SPLASH_MS = 2500;

  const S = {
    lang: null,             // locked language for the session: "hi" | "ta" | "en"
    convo: null,            // server-issued conversation state (sent back every turn)
    last: null,             // last server response (for "say again")
    ui: "idle",
    needsTap: false,
    speakToken: 0,
    rec: null,
    recToken: 0,
    heard: false,           // has the current recogniser picked up any speech yet?
    busy: false,
    reqToken: 0,            // bumped to drop the reply of a request the user has navigated away from
    retry: null,            // navigation request that failed; the next mic press sends it again
  };

  const t = (key) => UI[S.lang || "en"][key];

  // ======================================================================
  // Screens
  // ======================================================================
  // Screens: landing → splash → picker → intro → hub ⇄ main, with a short fade/slide between them.
  let screenToken = 0;
  function showScreen(name) {
    const screens = { landing: el.landing, splash: el.splash, picker: el.picker, intro: el.intro, hub: el.hub, main: el.assistant };
    const next = screens[name];
    const token = ++screenToken;
    el.body.dataset.screen = name;
    el.changeLang.hidden = name !== "main" && name !== "hub";
    el.homeBtn.hidden = name !== "main";
    const leaving = Object.values(screens).filter((s) => s !== next && !s.hidden);
    const reveal = () => {
      if (token !== screenToken) return;
      Object.values(screens).forEach((s) => {
        s.classList.remove("leaving", "entering");
        if (s !== next) s.hidden = true;
      });
      next.hidden = false;
      void next.offsetWidth;          // restart the enter animation
      next.classList.add("entering");
    };
    if (!leaving.length || !LEAVE_MS) return reveal();
    leaving.forEach((s) => { s.classList.remove("entering"); s.classList.add("leaving"); });
    setTimeout(reveal, LEAVE_MS);
  }

  function refreshChrome() {
    const l = S.lang;
    el.body.dataset.lang = l || "";
    document.documentElement.lang = l || "en";
    if (l) {
      el.brand.textContent = UI[l].name;
      el.langLabel.textContent = `${UI[l].lang} · ${UI[l].change}`;
      el.changeLang.setAttribute("aria-label", UI[l].change);
      el.againLabel.textContent = t(ended() ? "restart" : "again");
      el.homeLabel.textContent = t("home");
      el.homeBtn.setAttribute("aria-label", t("home"));
      el.hub.lang = l;
      el.hubTitle.textContent = UI[l].name;
      el.hubCards.forEach((c) => {
        c.querySelector(".hc-name").textContent = t("cards")[c.dataset.intent];
        c.querySelector(".hc-sub").hidden = l === "en";   // would just repeat the label
      });
      el.reportLabel.textContent = t("report");
      el.typeForms.forEach((f) => { f.elements[0].placeholder = t("typePh"); });
      [el.mic, el.hubMic].forEach((m) => m.setAttribute("aria-label", t("micAria")));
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
    el.status.textContent = el.hubStatus.textContent = t(key);
    el.whoLabel.textContent = state === "listening" ? t("you") : t("name");
    [el.mic, el.hubMic].forEach((m) => m.setAttribute("aria-pressed", state === "listening" ? "true" : "false"));
  }

  function notice(key) {
    if (!key) { el.notice.hidden = true; return; }
    el.notice.textContent = t(key);
    el.notice.hidden = false;
  }

  /** Something stopped the mic or the request. On the hub also say so right under the button:
   *  the footer notice alone is easy to miss, and the press then looks like it did nothing. */
  function problem(key) {
    notice(key);
    setUI("idle");
    if (onHub()) el.hubPrompt.textContent = t(key);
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
      u.rate = 1.1;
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
    if (onHub()) el.hubPrompt.textContent = segments.map((seg) => seg.text).join(" ");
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
    for (const box of [el.heard, el.hubHeard]) {
      box.hidden = !text;
      if (!text) continue;
      box.innerHTML = "";
      const b = document.createElement("b");
      b.textContent = t("heard");
      box.append(b, document.createTextNode(text));
    }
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
  // Result cards: a picture of what was just said. Purely visual: captions and voice don't use them.
  // One renderer per card type; each only fills the body of the shared shell.
  // ======================================================================
  const CARD_FEATURE = {   // which feature's accent + icon a card wears
    pension: "pension", schemes: "eligibility", complaint_filed: "file_complaint", complaint_status: "track_status",
  };
  const CARD_RENDERERS = {
    pension: renderPensionCard,
    schemes: renderSchemesCard,
    complaint_filed: renderComplaintFiledCard,
    complaint_status: renderComplaintStatusCard,
  };
  // Questions asked about the result: the card stays up until the talk moves on to something else.
  const CARD_STEPS = new Set(["offer_fix", "offer_address", "offer_apply", "anything_else", "end", "ask_lang",
    "ask_name", "confirm_name", "rep_age", "rep_confirm_age", "ask_gender"]);

  // ---- small pieces shared by the renderers ----
  const rupees = (n) => `₹${Number(n).toLocaleString("en-IN")}`;
  const spacedRef = (ref) => String(ref).replace(/(\d{3})(\d{3})/, "$1 $2");
  function cardBadge(card) {
    const b = node("p", "rc-badge", card.status_label);
    b.dataset.status = card.status;
    return b;
  }
  function cardRow(label, value, cls) {
    const row = node("div", `rc-row${cls ? ` ${cls}` : ""}`);
    row.append(node("span", "rc-label", label), node("span", "rc-value", value));
    return row;
  }

  /** Title row (icon + accent) and an empty body. */
  function cardShell(card) {
    const feature = CARD_FEATURE[card.type];
    el.resultCard.dataset.feature = feature;
    el.resultCard.dataset.type = card.type;
    el.resultCard.lang = S.lang;
    const head = node("div", "rc-head");
    const icon = node("span", "rc-icon");
    icon.setAttribute("aria-hidden", "true");
    icon.append(document.querySelector(`.hub-card[data-intent="${feature}"] svg`).cloneNode(true));
    const title = node("h2", "rc-title", card.title);
    title.id = "rcTitle";
    el.resultCard.setAttribute("aria-labelledby", "rcTitle");
    head.append(icon, title);
    const body = node("div", "rc-body");
    el.resultCard.replaceChildren(head, body);
    return { head, body };
  }

  function renderPensionCard(card, { head, body }) {
    if (card.status) head.append(cardBadge(card));
    if (card.reason) body.append(cardRow(card.labels.reason, card.reason, "wide"));
    if (card.monthly != null) body.append(cardRow(card.labels.monthly, rupees(card.monthly), "num"));
    if (card.pending != null) body.append(cardRow(card.labels.pending, rupees(card.pending), "num"));
    if (card.deadline) body.append(cardRow(card.labels.deadline, card.deadline, "wide"));
    if (card.ticket) body.append(cardRow(card.labels.ticket, spacedRef(card.ticket), "wide ref"));
  }

  function renderSchemesCard(card, { head, body }) {
    head.append(node("span", "rc-count", String(card.items.length)));
    const list = node("ul", "rc-schemes");
    list.tabIndex = 0;                     // keyboard users can scroll it
    card.items.forEach((item) => {
      const li = node("li");
      li.append(node("strong", null, item.name), node("span", null, item.how));
      list.append(li);
    });
    body.append(list);
  }

  function renderComplaintFiledCard(card, { head, body }) {
    head.append(cardBadge(card));
    body.append(
      cardRow(card.labels.text, card.text, "wide"),
      cardRow(card.labels.ref, spacedRef(card.ref), "wide ref big"),
    );
  }

  function renderComplaintStatusCard(card, { head, body }) {
    if (card.status) head.append(cardBadge(card));
    body.append(
      cardRow(card.labels.ref, spacedRef(card.ref), "wide ref"),
      cardRow(card.labels.next_step, card.next_step, "wide"),
    );
  }

  function showCard(card) {
    const render = card && CARD_RENDERERS[card.type];
    el.assistant.classList.toggle("has-card", !!render);
    el.resultCard.hidden = !render;
    // The green number box steps aside while the card shows that same number.
    const number = render && (card.ref || card.ticket);
    el.ticket.classList.toggle("on-card", !!number && spacedRef(number) === el.ticketRef.textContent);
    if (!render) return el.resultCard.replaceChildren();
    render(card, cardShell(card));
    el.resultCard.style.animation = "none"; void el.resultCard.offsetWidth; el.resultCard.style.animation = "";
  }

  /** After each reply: new card, keep the current one, or clear it. Also tints the screen. */
  function updateCard(resp) {
    if (resp.card) showCard(resp.card);
    else if (!CARD_STEPS.has(resp.state.step)) showCard(null);
    const asking = ["ask_intent", "simple_pension_q", "simple_elig_q"].includes(resp.state.step);
    el.body.dataset.feature = asking ? "" : resp.state.intent || "";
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
    const both = (d) => (two ? `${d[L]} · ${d.en}` : d.en);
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
      row.append(node("dt", null, both(h.label)));
      const v = h.value[L] === h.value.en ? h.value.en : `${h.value[L]} · ${h.value.en}`;
      row.append(node("dd", null, v));
      meta.append(row);
    });
    root.append(meta);

    // Part 1: summary — every outcome in the chosen language + English
    root.append(node("h2", "pr-section-title", both(r.summary_title)));
    const list = node("section", "pr-items");
    r.items.forEach((it) => {
      const item = node("div", "pr-item");
      const lab = node("h3", "pr-label");
      lab.append(node("span", null, it.label[L], L));
      if (two) lab.append(node("span", "pr-label-en", it.label.en, "en"));
      item.append(lab);
      item.append(node("p", "pr-val", it.value[L], L));
      if (two) item.append(node("p", "pr-val pr-en", it.value.en, "en"));
      list.append(item);
    });
    root.append(list);

    // Part 2: the whole conversation, turn by turn
    root.append(node("h2", "pr-section-title pr-break", both(r.transcript_title)));
    const tr = node("section", "pr-transcript");
    if (!r.transcript.length) tr.append(node("p", "pr-val", both(r.no_turns)));
    r.transcript.forEach((t) => {
      const row = node("div", `pr-turn ${t.who}`);
      row.append(node("div", "pr-who", `${both(r.speakers[t.who])}:`));
      const said = node("div", "pr-said");
      said.append(node("p", "pr-said-main", t.text, t.who === "agent" ? L : null));
      if (t.en && two) said.append(node("p", "pr-said-en", t.en, "en"));
      row.append(said);
      tr.append(row);
    });
    root.append(tr);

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
    for (const raw of transcripts) {
      const text = raw.normalize("NFC").replace(/\u093C/g, "");   // ज़ / ज spelling variants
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

  function onPickMic() {
    // Same rule as the hub mic: a press means "I want to talk". It only ends the turn once something was said.
    if (S.ui === "listening" && S.heard) return stopListening(false);
    listenForLanguage();
  }

  /** Nothing matched: say the three names, then listen again with the next recogniser. */
  async function repromptLanguage(attempt) {
    pickStatus(PICK.retry);
    const token = ++S.speakToken;
    setUI("speaking");
    await voicesReady();
    await sayLine(PICK_REPROMPT, "en", pickVoice("en").voice, token);
    if (token !== S.speakToken || el.body.dataset.screen !== "picker") return;  // a card or the mic was pressed
    listenForLanguage(attempt);
  }

  function listenForLanguage(attempt = 0) {
    if (!SR) return pickStatus(PICK.noSR);
    stopSpeaking();
    stopListening(true);
    const token = ++S.recToken;
    const rec = new SR();
    S.rec = rec;
    rec.lang = PICK_RECOGNISERS[attempt];
    rec.interimResults = true;
    rec.maxAlternatives = 5;
    rec.continuous = false;

    S.heard = false;
    let sent = false, last = "", silence = null;
    const finish = (lang, msg) => {
      if (sent || token !== S.recToken) return;
      sent = true;
      clearTimeout(silence);
      try { rec.abort(); } catch (_) {}
      S.rec = null;
      setUI("idle");
      if (lang) return chooseLanguage(lang);
      if (msg === PICK.retry && attempt + 1 < PICK_RECOGNISERS.length) return repromptLanguage(attempt + 1);
      pickStatus(msg);
    };
    // Count silence only once the mic is really open: Chrome may still be asking for permission.
    rec.onaudiostart = () => {
      silence = setTimeout(() => { if (!S.heard) finish(null, PICK.silent); }, NO_SPEECH_MS + 500);
    };

    rec.onspeechstart = () => { if (token === S.recToken) S.heard = true; };
    rec.onresult = (e) => {
      if (token !== S.recToken) return;
      S.heard = true;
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
      pickStatus(attempt ? PICK.retry : PICK.listening);   // keep the hint up while retrying
      setUI("listening");
    } catch (_) {
      finish(null, PICK.retry);
    }
  }

  function chooseLanguage(lang, skipIntro) {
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
      if (S.lang !== lang) return;
      if (skipIntro) goHub();
      else showIntro(lang);
    }, 280);
  }

  // ======================================================================
  // Onboarding: welcome splash + typewriter intro
  // ======================================================================
  let splashTimer = null;
  function showSplash() {
    showScreen("splash");
    splashTimer = setTimeout(leaveSplash, SPLASH_MS);
  }
  function leaveSplash() {
    if (el.body.dataset.screen !== "splash") return;
    clearTimeout(splashTimer);
    backToPicker(true);
  }

  const segmenter = window.Intl && Intl.Segmenter ? new Intl.Segmenter(undefined, { granularity: "grapheme" }) : null;
  const graphemes = (text) => (segmenter ? Array.from(segmenter.segment(text), (x) => x.segment) : Array.from(text));
  let introToken = 0;
  const pause = (ms) => new Promise((r) => setTimeout(r, ms));

  function typeInto(target, text, speed, token) {
    if (REDUCED_MOTION) { target.textContent = text; return Promise.resolve(token === introToken); }
    const parts = graphemes(text);   // whole Tamil/Devanagari clusters, never half a letter
    target.classList.add("typing");
    return new Promise((resolve) => {
      let i = 0;
      const iv = setInterval(() => {
        if (token !== introToken) { clearInterval(iv); target.classList.remove("typing"); return resolve(false); }
        target.textContent += parts[i++];
        if (i >= parts.length) { clearInterval(iv); target.classList.remove("typing"); resolve(true); }
      }, speed);
    });
  }

  async function showIntro(lang) {
    const c = INTRO[lang];
    const token = ++introToken;
    el.intro.lang = lang;
    el.introHead.textContent = "";
    el.introLead.textContent = "";
    el.introList.innerHTML = "";
    el.introStart.hidden = true;
    el.introSkipLabel.textContent = c.skip;
    el.introStartLabel.textContent = c.start;
    el.introSkip.setAttribute("aria-label", `${c.skip} · Skip`);
    el.introSr.textContent = `${c.head} ${c.lead} ${c.items.join(". ")}.`;
    showScreen("intro");
    setTimeout(() => { if (token === introToken) el.introSkip.focus({ preventScroll: true }); }, LEAVE_MS + 50);
    await pause(LEAVE_MS + 220);
    // Read each line aloud while it types; the next line waits for both.
    await voicesReady();
    const { voice } = pickVoice(lang);
    const speech = ++S.speakToken;
    if (synth) synth.cancel();
    const line = (target, text, speed) =>
      Promise.all([typeInto(target, text, speed, token), sayLine(text, lang, voice, speech)])
        .then(([typed]) => typed && token === introToken);
    el.intro.classList.add("talking");
    if (!(await line(el.introHead, c.head, 34))) return;
    await pause(200);
    if (!(await line(el.introLead, c.lead, 22))) return;
    for (const item of c.items) {
      if (token !== introToken) return;
      const li = document.createElement("li");
      const span = document.createElement("span");
      li.append(span);
      el.introList.append(li);
      if (!(await line(span, item, 18))) return;
      await pause(120);
    }
    el.intro.classList.remove("talking");
    if (token !== introToken) return;
    el.introStart.hidden = false;
    el.introStart.focus({ preventScroll: true });
  }

  /** Speak one intro line in the chosen language. Same rule as the conversation: even when Chrome
   *  lists no voice for it (often Tamil), still speak with the language set — the browser/OS may have
   *  an unlisted voice for ta-IN. */
  async function sayLine(text, lang, voice, token) {
    if (!synth) return;
    for (const sentence of splitSentences(text)) {
      if (token !== S.speakToken) return;
      const blocked = await speakOne(sentence, lang, voice, token);
      if (blocked) return;
    }
  }

  function finishIntro() {
    if (el.body.dataset.screen !== "intro" || !S.lang) return;
    introToken++;                     // stops any typing in progress
    stopSpeaking();                   // …and the intro voice
    el.intro.classList.remove("talking");
    goHub();
  }

  // ======================================================================
  // Home hub
  // ======================================================================
  const onHub = () => el.body.dataset.screen === "hub";
  const ended = () => !!S.convo && S.convo.step === "end";

  /** Leave whatever is happening (speech, mic, a pending reply) and open a screen with a fresh task.
   *  The server keeps the person's profile, session and transcript for the report. */
  function navigate(screen, payload) {
    cancelRequest();
    stopListening(true);
    stopSpeaking();
    S.needsTap = false;
    S.last = null;
    showHeard("");
    el.ticket.hidden = true;
    el.again.disabled = true;
    notice(null);
    showScreen(screen);
    renderCaptions([]);
    showCard(null);
    el.body.dataset.feature = "";
    refreshChrome();
    send({ ...payload, lang: S.lang });
  }
  const goHub = () => navigate("hub", { event: "hub" });
  // A card opens its feature directly: the server is told the intent, nothing is classified.
  const openFeature = (intent) => navigate("main", { event: "start_intent", intent });

  function backToPicker(initial) {
    introToken++;
    clearTimeout(splashTimer);
    cancelRequest();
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
    if (!SR) { setUI("idle"); if (!onHub()) el.typeInput.focus(); return; }
    stopListening(true);
    const token = ++S.recToken;
    const rec = new SR();
    S.rec = rec;
    rec.lang = LANG_CODE[S.lang];
    rec.interimResults = true;
    rec.maxAlternatives = 3;
    rec.continuous = false;

    S.heard = false;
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
      // Silence on the hub just means they are looking at the cards: rest, don't apologise.
      if (payload && payload.event === "noinput" && onHub()) return setUI("idle");
      if (payload) send(payload);
    };

    const silenceTimer = setTimeout(() => {
      if (!S.heard) finish({ event: "noinput" });
    }, NO_SPEECH_MS);
    const maxTimer = setTimeout(() => { try { rec.stop(); } catch (_) {} }, MAX_LISTEN_MS);

    rec.onspeechstart = () => { if (token === S.recToken) S.heard = true; };
    rec.onresult = (e) => {
      if (token !== S.recToken) return;
      S.heard = true;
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
        finish(null); return problem("micBlocked");
      }
      if (e.error === "network") { finish(null); return problem("network"); }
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
      notice(null);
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
  function cancelRequest() {
    S.reqToken++;
    S.busy = false;
    S.retry = null;
  }

  async function send(payload) {
    if (S.busy) return;
    const token = ++S.reqToken;
    S.busy = true;
    S.retry = null;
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
      if (token !== S.reqToken) return;
      S.busy = false;
      if (payload.event === "hub" || payload.event === "start_intent") S.retry = payload;
      problem("server");
      return;
    }
    if (token !== S.reqToken) return;   // user went somewhere else meanwhile
    S.busy = false;
    await handle(resp);
  }

  async function handle(resp) {
    S.convo = resp.state;
    S.last = resp;
    if (onHub() && resp.state.step !== "ask_intent") showScreen("main");   // a feature was recognised
    refreshChrome();
    renderCaptions(resp.segments);
    el.again.disabled = false;
    if (resp.ticket) showTicket(resp.ticket);
    updateCard(resp);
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
    if (S.retry) { notice(null); return send(S.retry); }
    if (S.needsTap) {               // audio was blocked: this tap unlocks it
      S.needsTap = false;
      if (S.last) return speakThenListen(S.last);
    }
    // The hub starts listening by itself after its prompt, so a press there usually means "I want to
    // talk", not "stop": keep listening (with a fresh time window) until something has been said.
    if (S.ui === "listening" && onHub() && !S.heard) return startListening();
    if (S.ui === "listening") return stopListening(false);   // finish now, send what we have
    if (S.ui === "thinking") return;
    if (S.ui === "speaking") { stopSpeaking(); allCaptionsOn(); return startListening(); }
    if (ended() || !S.convo) return goHub();
    startListening();
  }

  function onAgain() {
    if (!S.last) return;
    if (ended()) return goHub();    // after goodbye this button is "Start again"
    S.needsTap = false;
    stopListening(true);
    renderCaptions(S.last.segments);
    speakThenListen(S.last);
  }

  el.cards.forEach((c) => c.addEventListener("click", () => chooseLanguage(c.dataset.lang)));
  el.pickMic.addEventListener("click", onPickMic);
  el.mic.addEventListener("click", onMic);
  el.hubMic.addEventListener("click", onMic);
  el.hubCards.forEach((c) => c.addEventListener("click", () => openFeature(c.dataset.intent)));
  el.homeBtn.addEventListener("click", goHub);
  el.again.addEventListener("click", onAgain);
  el.reportBtn.addEventListener("click", onReport);
  el.landingStart.addEventListener("click", showSplash);   // into the existing onboarding
  el.splashBtn.addEventListener("click", leaveSplash);
  el.introSkip.addEventListener("click", finishIntro);
  el.introStart.addEventListener("click", finishIntro);
  el.changeLang.addEventListener("click", () => backToPicker());

  // Keyboard: buttons work with Tab + Enter/Space. Space elsewhere = mic, R = say again.
  document.addEventListener("keydown", (e) => {
    if (e.target instanceof HTMLInputElement || e.altKey || e.ctrlKey || e.metaKey) return;
    const screen = el.body.dataset.screen;
    if (screen === "intro" && e.key === "Escape") { e.preventDefault(); return finishIntro(); }
    if (screen === "splash" && (e.key === "Enter" || e.code === "Space" || e.key === "Escape")) { e.preventDefault(); return leaveSplash(); }
    if (screen === "intro" || screen === "splash" || screen === "landing") return;
    if (e.target instanceof HTMLButtonElement) return;
    const onPicker = el.body.dataset.screen === "picker";
    if (e.code === "Space") { e.preventDefault(); onPicker ? onPickMic() : onMic(); }
    else if (!onPicker && (e.key === "r" || e.key === "R")) { e.preventDefault(); onAgain(); }
  });

  // Typed fallback: for browsers without SpeechRecognition, or ?type=1 for testing.
  if (!SR || params.has("type")) el.typeForms.forEach((f) => { f.hidden = false; });
  el.typeForms.forEach((form) => form.addEventListener("submit", (e) => {
    e.preventDefault();
    const input = form.elements[0];
    const text = input.value.trim();
    if (!text || !S.convo) return;
    input.value = "";
    stopListening(true);
    stopSpeaking();
    S.needsTap = false;
    showHeard(text);
    send({ event: "utterance", text, confidence: 1 });
  }));

  // LLM seam status (never required)
  fetch("/api/config").then((r) => r.json()).then((c) => {
    el.llm.textContent = `LLM: ${c.llm}`;
  }).catch(() => { el.llm.textContent = "LLM: key not set"; });

  // ---------- go: start on the landing page ----------
  // Frame style experiment: /?frame=dots (default) | doc | corners | none
  const FRAMES = ["dots", "doc", "corners", "none"];
  el.body.dataset.frame = FRAMES.includes(params.get("frame")) ? params.get("frame") : "dots";

  // /?lang=xx is a testing shortcut: skip the landing, splash, picker and intro.
  if (params.has("lang") && LANG_CODE[params.get("lang")]) {
    backToPicker(true);
    chooseLanguage(params.get("lang"), true);
  } else {
    showScreen("landing");
  }
})();
