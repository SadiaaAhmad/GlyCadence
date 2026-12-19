import 'package:flutter/foundation.dart';
import 'package:flutter_tts/flutter_tts.dart';
import 'package:speech_to_text/speech_to_text.dart';

class VoiceService {
  final SpeechToText _stt = SpeechToText();
  final FlutterTts _tts = FlutterTts();

  bool _sttAvailable = false;
  bool isListening = false;
  bool isSpeaking = false;
  bool _romanUrduMode = false;

  Map<String, String>? _englishVoice;
  Map<String, String>? _romanUrduVoice;
  String? _activeProfile; // 'en' or 'ru'

  static final RegExp _romanUrduPattern = RegExp(
    r'\b(assalam|walaikum|salam|aap|aapki|aapke|aapko|hai|hain|hoon|tha|thi|mein|liye|kya|nahi|nahin|kar|karein|karti|karta|rahe|rahi|raha|shukriya|zaroor|khana|khane|sehat|dawai|pareshani|sukoon|bohat|bahut|bilkul|aaj|raat|subah|thori|thoda|samajh|sakti|sakta|chal|madad|khayal|rakhein|batayein)\b',
    caseSensitive: false,
  );

  Future<void> init() async {
    try {
      _sttAvailable = await _stt.initialize();
    } catch (e) {
      debugPrint('STT init skipped: $e');
      _sttAvailable = false;
    }
    try {
      await _tts.setVolume(1.0);
      await _tts.awaitSpeakCompletion(false);
      await _discoverBestVoices();
      await _applyVoiceProfile(useRomanUrdu: _romanUrduMode);

      _tts.setStartHandler(() => isSpeaking = true);
      _tts.setCompletionHandler(() => isSpeaking = false);
      _tts.setCancelHandler(() => isSpeaking = false);
      _tts.setErrorHandler((_) => isSpeaking = false);
    } catch (e) {
      debugPrint('TTS init skipped: $e');
    }
  }

  Future<void> _discoverBestVoices() async {
    final raw = await _tts.getVoices;
    if (raw is! List) return;

    final voices = raw
        .whereType<Map>()
        .where((v) => v['name'] != null && v['locale'] != null)
        .map((v) => {
              'name': v['name'].toString(),
              'locale': v['locale'].toString(),
            })
        .toList();

    // 1. Best smooth natural English voice (Studio/Network Neural US/UK female preferred)
    int scoreEnglish(Map<String, String> v) {
      final name = v['name']!.toLowerCase();
      final loc = v['locale']!.toLowerCase().replaceAll('_', '-');
      if (!loc.startsWith('en-us') && !loc.startsWith('en-gb') && !loc.startsWith('en-au')) {
        return -1;
      }
      int s = 10;
      if (loc.startsWith('en-us')) s += 20;
      if (loc.startsWith('en-gb')) s += 16;
      // Top studio-smooth Google Android neural voices (Pixel / Google Speech Services)
      if (name.contains('tpf-network')) s += 90;
      if (name.contains('sfg-network')) s += 85;
      if (name.contains('iob-network')) s += 82;
      if (name.contains('gba-network')) s += 80;
      if (name.contains('tpc-network')) s += 78;
      if (name.contains('network')) s += 55;
      if (name.contains('neural') || name.contains('wavenet') || name.contains('natural') || name.contains('studio')) s += 50;
      if (name.contains('enhanced') || name.contains('premium')) s += 35;
      if (name.contains('tpf-local') || name.contains('sfg-local')) s += 30;
      return s;
    }

    // 2. Best crystal-clear voice for Roman Urdu (Urdu written in English alphabets):
    // South-Asian English Neural (en-IN / en-PK) natively pronounces Pakistani/Urdu Latin words cleanly!
    int scoreRomanUrdu(Map<String, String> v) {
      final name = v['name']!.toLowerCase();
      final loc = v['locale']!.toLowerCase().replaceAll('_', '-');
      if (!loc.startsWith('en-in') && !loc.startsWith('en-pk') && !loc.startsWith('ur')) {
        return -1;
      }
      int s = 10;
      if (loc.startsWith('en-in')) s += 40;
      if (loc.startsWith('en-pk')) s += 42;
      // Google Android top South-Asian neural female voices (ultra-clear for Roman Urdu)
      if (name.contains('enc-network')) s += 95;
      if (name.contains('ene-network')) s += 90;
      if (name.contains('ahp-network')) s += 86;
      if (name.contains('end-network')) s += 82;
      if (name.contains('network')) s += 55;
      if (name.contains('neural') || name.contains('natural') || name.contains('wavenet')) s += 50;
      if (name.contains('enc-local') || name.contains('ene-local')) s += 35;
      // Pure ur-PK voices expect Arabic script, so keep as last fallback only
      if (loc.startsWith('ur')) s -= 20;
      return s;
    }

    Map<String, String>? bestEn;
    int bestEnScore = 0;
    Map<String, String>? bestRu;
    int bestRuScore = 0;

    for (final v in voices) {
      final se = scoreEnglish(v);
      if (se > bestEnScore) {
        bestEnScore = se;
        bestEn = v;
      }
      final sr = scoreRomanUrdu(v);
      if (sr > bestRuScore) {
        bestRuScore = sr;
        bestRu = v;
      }
    }

    _englishVoice = bestEn;
    _romanUrduVoice = bestRu ?? bestEn;
    debugPrint('VoiceService selected EN=$_englishVoice | RU=$_romanUrduVoice');
  }

  Future<void> _applyVoiceProfile({required bool useRomanUrdu}) async {
    final desired = useRomanUrdu ? 'ru' : 'en';
    if (_activeProfile == desired) return;
    _activeProfile = desired;

    if (useRomanUrdu) {
      await _tts.setLanguage('en-IN');
      await _tts.setSpeechRate(0.47);
      await _tts.setPitch(1.02);
      if (_romanUrduVoice != null) {
        await _tts.setVoice(_romanUrduVoice!);
      }
    } else {
      await _tts.setLanguage('en-US');
      await _tts.setSpeechRate(0.50);
      await _tts.setPitch(1.0);
      if (_englishVoice != null) {
        await _tts.setVoice(_englishVoice!);
      }
    }
  }

  bool _looksLikeRomanUrdu(String text) {
    final matches = _romanUrduPattern.allMatches(text);
    return matches.length >= 2;
  }

  String _cleanForSpeech(String raw, {required bool romanUrdu}) {
    var s = raw
        .replaceAll(RegExp(r'[*_`#]+'), '')
        .replaceAll('—', ', ')
        .replaceAll('–', ' to ')
        .replaceAll('·', ', ')
        .replaceAll(RegExp(r'\s+'), ' ')
        .trim();
    if (romanUrdu) {
      s = s
          .replaceAll(RegExp(r'\bmg/dL\b', caseSensitive: false), 'm g per d l')
          .replaceAll(RegExp(r'\bAssalam-o-Alaikum\b', caseSensitive: false), 'Assalam o Alaikum');
    } else {
      s = s
          .replaceAll(RegExp(r'\bmg/dL\b', caseSensitive: false), 'milligrams per deciliter')
          .replaceAll(RegExp(r'\b(\d+)\s*g\s+carbs\b', caseSensitive: false), r'$1 grams of carbs')
          .replaceAll(RegExp(r'\b(\d+)\s*g\s+protein\b', caseSensitive: false), r'$1 grams of protein');
    }
    return s;
  }

  Future<void> setRomanUrdu(bool enabled) async {
    _romanUrduMode = enabled;
    try {
      await _applyVoiceProfile(useRomanUrdu: enabled);
    } catch (_) {}
  }

  bool get isRomanUrdu => _romanUrduMode;
  bool get micAvailable => _sttAvailable;

  Future<void> speak(String text, {bool? forceRomanUrdu}) async {
    if (text.trim().isEmpty) return;
    try {
      await _tts.stop();
      final useRu = forceRomanUrdu ?? (_romanUrduMode || _looksLikeRomanUrdu(text));
      await _applyVoiceProfile(useRomanUrdu: useRu);
      final cleaned = _cleanForSpeech(text, romanUrdu: useRu);
      isSpeaking = true;
      await _tts.speak(cleaned);
    } catch (e) {
      isSpeaking = false;
      debugPrint('TTS speak error: $e');
    }
  }

  Future<void> stopSpeaking() async {
    try {
      await _tts.stop();
    } catch (_) {}
    isSpeaking = false;
  }

  Future<void> startListening({
    required void Function(String partial) onPartial,
    required void Function(String finalText) onFinal,
  }) async {
    if (!_sttAvailable) {
      _sttAvailable = await _stt.initialize();
    }
    if (!_sttAvailable) return;
    await stopSpeaking();
    isListening = true;
    await _stt.listen(
      localeId: _romanUrduMode ? 'en_IN' : 'en_US',
      listenOptions: SpeechListenOptions(
        partialResults: true,
        listenMode: ListenMode.dictation,
      ),
      listenFor: const Duration(seconds: 25),
      pauseFor: const Duration(seconds: 3),
      onResult: (res) {
        onPartial(res.recognizedWords);
        if (res.finalResult) {
          isListening = false;
          if (res.recognizedWords.trim().isNotEmpty) {
            onFinal(res.recognizedWords.trim());
          }
        }
      },
    );
  }

  Future<void> stopListening() async {
    try {
      await _stt.stop();
    } catch (_) {}
    isListening = false;
  }
}
