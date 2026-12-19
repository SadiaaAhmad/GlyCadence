"use client";

import { useCallback, useEffect, useRef, useState } from "react";

interface SpeechRecognitionEventLike {
  results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal?: boolean }>;
}

interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onend: (() => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  start: () => void;
  stop: () => void;
}

const ROMAN_URDU_RE =
  /\b(assalam|walaikum|salam|aap|aapki|aapke|aapko|hai|hain|hoon|tha|thi|mein|liye|kya|nahi|nahin|kar|karein|rahe|rahi|raha|shukriya|zaroor|khana|khane|sehat|dawai|pareshani|sukoon|bohat|bahut|bilkul|aaj|raat|subah|thori|thoda|samajh|sakti|madad|khayal|rakhein|batayein)\b/gi;

function looksLikeRomanUrdu(text: string): boolean {
  const matches = text.match(ROMAN_URDU_RE);
  return (matches?.length ?? 0) >= 2;
}

function pickBestVoice(voices: SpeechSynthesisVoice[], romanUrdu: boolean): SpeechSynthesisVoice | null {
  if (!voices.length) return null;

  let best: SpeechSynthesisVoice | null = null;
  let bestScore = -1;

  for (const v of voices) {
    const name = v.name.toLowerCase();
    const lang = v.lang.toLowerCase().replace("_", "-");
    let score = -1;

    if (romanUrdu) {
      // South-Asian Neural English (en-IN) reads Roman Urdu in English alphabets with crystal-clear pronunciation
      if (lang.startsWith("en-in") || lang.startsWith("en-pk") || lang.startsWith("ur")) {
        score = 20;
        if (lang.startsWith("en-in") || lang.startsWith("en-pk")) score += 40;
        if (name.includes("neerja") || name.includes("swara")) score += 80;
        if (name.includes("natural") || name.includes("online") || name.includes("neural")) score += 60;
        if (name.includes("google")) score += 45;
        if (name.includes("heera") || name.includes("ravi")) score += 30;
        if (lang.startsWith("ur")) score -= 20;
      }
    } else {
      // Smooth, natural studio English voice (Aria / Jenny / Google US / Samantha)
      if (lang.startsWith("en-us") || lang.startsWith("en-gb") || lang.startsWith("en-au")) {
        score = 20;
        if (lang.startsWith("en-us")) score += 20;
        if (lang.startsWith("en-gb")) score += 16;
        if (name.includes("aria") || name.includes("jenny") || name.includes("sonia")) score += 85;
        if (name.includes("natural") || name.includes("online") || name.includes("neural")) score += 65;
        if (name.includes("google us english") || name.includes("google uk english female")) score += 60;
        if (name.includes("samantha") || name.includes("ava") || name.includes("zira")) score += 35;
      }
    }

    if (score > bestScore) {
      bestScore = score;
      best = v;
    }
  }
  return best;
}

function cleanSpeechText(raw: string, romanUrdu: boolean): string {
  let s = raw
    .replace(/[*_`#]+/g, "")
    .replace(/—/g, ", ")
    .replace(/–/g, " to ")
    .replace(/·/g, ", ")
    .replace(/\s+/g, " ")
    .trim();
  if (romanUrdu) {
    s = s.replace(/\bmg\/dL\b/gi, "m g per d l").replace(/\bAssalam-o-Alaikum\b/gi, "Assalam o Alaikum");
  } else {
    s = s.replace(/\bmg\/dL\b/gi, "milligrams per deciliter");
  }
  return s;
}

export function useVoiceAssistant() {
  const [micSupported, setMicSupported] = useState(false);
  const [ttsSupported, setTtsSupported] = useState(false);
  const [listening, setListening] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [liveTranscript, setLiveTranscript] = useState("");
  const recRef = useRef<SpeechRecognitionLike | null>(null);
  const voicesRef = useRef<SpeechSynthesisVoice[]>([]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const w = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionLike;
      webkitSpeechRecognition?: new () => SpeechRecognitionLike;
    };
    setMicSupported(Boolean(w.SpeechRecognition || w.webkitSpeechRecognition));
    const hasTts = "speechSynthesis" in window;
    setTtsSupported(hasTts);
    if (hasTts) {
      const loadVoices = () => {
        voicesRef.current = window.speechSynthesis.getVoices();
      };
      loadVoices();
      window.speechSynthesis.onvoiceschanged = loadVoices;
    }
  }, []);

  const stopSpeaking = useCallback(() => {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    setSpeaking(false);
  }, []);

  const speak = useCallback((text: string, forceRomanUrdu?: boolean) => {
    if (typeof window === "undefined" || !("speechSynthesis" in window) || !text.trim()) return;
    window.speechSynthesis.cancel();
    const isRu = forceRomanUrdu ?? looksLikeRomanUrdu(text);
    const voices = voicesRef.current.length ? voicesRef.current : window.speechSynthesis.getVoices();
    const chosen = pickBestVoice(voices, isRu);

    const utter = new SpeechSynthesisUtterance(cleanSpeechText(text, isRu));
    if (chosen) {
      utter.voice = chosen;
      utter.lang = chosen.lang;
    } else {
      utter.lang = isRu ? "en-IN" : "en-US";
    }
    utter.rate = isRu ? 0.95 : 0.98;
    utter.pitch = isRu ? 1.02 : 1.0;
    utter.onstart = () => setSpeaking(true);
    utter.onend = () => setSpeaking(false);
    utter.onerror = () => setSpeaking(false);
    window.speechSynthesis.speak(utter);
  }, []);

  const stopListening = useCallback(() => {
    try {
      recRef.current?.stop();
    } catch {
      // ignore
    }
    setListening(false);
  }, []);

  const startListening = useCallback(
    (onFinalTranscript: (text: string) => void, romanUrdu = false) => {
      if (typeof window === "undefined") return;
      const w = window as unknown as {
        SpeechRecognition?: new () => SpeechRecognitionLike;
        webkitSpeechRecognition?: new () => SpeechRecognitionLike;
      };
      const Ctor = w.SpeechRecognition || w.webkitSpeechRecognition;
      if (!Ctor) return;

      stopSpeaking();
      const rec = new Ctor();
      rec.lang = romanUrdu ? "en-IN" : "en-US";
      rec.interimResults = true;
      rec.continuous = false;

      let latest = "";
      rec.onresult = (ev) => {
        let joined = "";
        for (let i = 0; i < ev.results.length; i += 1) {
          joined += ev.results[i][0]?.transcript ?? "";
        }
        latest = joined.trim();
        setLiveTranscript(latest);
      };
      rec.onerror = () => {
        setListening(false);
      };
      rec.onend = () => {
        setListening(false);
        if (latest) {
          onFinalTranscript(latest);
          setLiveTranscript("");
        }
      };

      recRef.current = rec;
      setLiveTranscript("");
      setListening(true);
      rec.start();
    },
    [stopSpeaking]
  );

  return {
    micSupported,
    ttsSupported,
    listening,
    speaking,
    liveTranscript,
    startListening,
    stopListening,
    speak,
    stopSpeaking,
  };
}
