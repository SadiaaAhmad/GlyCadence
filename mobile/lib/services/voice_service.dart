import 'package:flutter/foundation.dart';
import 'package:flutter_tts/flutter_tts.dart';
import 'package:speech_to_text/speech_to_text.dart';

class VoiceService {
  final SpeechToText _stt = SpeechToText();
  final FlutterTts _tts = FlutterTts();

  bool _sttAvailable = false;
  bool isListening = false;
  bool isSpeaking = false;

  Future<void> init() async {
    try {
      _sttAvailable = await _stt.initialize();
    } catch (e) {
      debugPrint('STT init skipped: $e');
      _sttAvailable = false;
    }
    try {
      await _tts.setLanguage('en-US');
      await _tts.setSpeechRate(0.48);
      await _tts.setPitch(1.0);
      _tts.setStartHandler(() => isSpeaking = true);
      _tts.setCompletionHandler(() => isSpeaking = false);
      _tts.setCancelHandler(() => isSpeaking = false);
    } catch (e) {
      debugPrint('TTS init skipped: $e');
    }
  }

  bool get micAvailable => _sttAvailable;

  Future<void> speak(String text) async {
    if (text.trim().isEmpty) return;
    try {
      await _tts.stop();
      isSpeaking = true;
      await _tts.speak(text);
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
