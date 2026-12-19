import 'dart:async';
import 'package:flutter/material.dart';
import '../services/api_client.dart';
import '../services/voice_service.dart';
import '../theme.dart';

class ExerciseScreen extends StatefulWidget {
  final GlyApiClient api;
  final VoiceService voice;
  final String patientId;

  const ExerciseScreen({super.key, required this.api, required this.voice, required this.patientId});

  @override
  State<ExerciseScreen> createState() => _ExerciseScreenState();
}

class _ExerciseScreenState extends State<ExerciseScreen> {
  Map<String, dynamic>? _card;
  List<Map<String, dynamic>> _routines = [];
  Map<String, dynamic>? _selected;
  bool _loading = true;
  String? _error;

  final _preSugarCtrl = TextEditingController();
  double? _preSugar;
  int _secondsLeft = 900;
  bool _running = false;
  Timer? _timer;
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _timer?.cancel();
    _preSugarCtrl.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final res = await widget.api.getExercisePlan(widget.patientId);
      final cards = ((res['mover'] as Map<String, dynamic>?)?['cards'] as List<dynamic>?) ?? [];
      if (cards.isNotEmpty && mounted) {
        final c = cards.first as Map<String, dynamic>;
        final rts = (c['recommended_routines'] as List<dynamic>? ?? []).cast<Map<String, dynamic>>();
        setState(() {
          _card = c;
          _routines = rts;
          if (_selected == null && rts.isNotEmpty) {
            _selected = rts.first;
            _secondsLeft = ((rts.first['duration_min'] as num?)?.toInt() ?? 15) * 60;
          }
        });
      }
    } catch (_) {
      if (mounted) setState(() => _error = 'Could not load exercise routines.');
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  void _selectRoutine(Map<String, dynamic> r) {
    _timer?.cancel();
    setState(() {
      _selected = r;
      _running = false;
      _secondsLeft = ((r['duration_min'] as num?)?.toInt() ?? 15) * 60;
    });
  }

  void _toggleTimer() {
    if (_running) {
      _timer?.cancel();
      setState(() => _running = false);
      return;
    }
    setState(() => _running = true);
    _timer = Timer.periodic(const Duration(seconds: 1), (t) {
      if (_secondsLeft <= 1) {
        t.cancel();
        if (mounted) setState(() { _secondsLeft = 0; _running = false; });
      } else {
        if (mounted) setState(() => _secondsLeft -= 1);
      }
    });
  }

  Future<void> _finishAndSave() async {
    if (_selected == null) return;
    _timer?.cancel();
    setState(() { _running = false; _saving = true; });
    try {
      final dur = (_selected!['duration_min'] as num?)?.toInt() ?? 15;
      await widget.api.logExercise(
        widget.patientId,
        (_selected!['activity_type'] ?? 'post_meal_walk').toString(),
        dur,
        (_selected!['intensity'] ?? 'moderate').toString(),
      );
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Saved $dur min ${_selected!['title']}.')));
      }
      await _load();
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final weeklyMin = (_card?['weekly_minutes'] as num?)?.toInt() ?? 0;
    final targetMin = (_card?['target_minutes'] as num?)?.toInt() ?? 150;
    final resCount = (_card?['resistance_sessions'] as num?)?.toInt() ?? 0;
    final resTarget = (_card?['target_resistance'] as num?)?.toInt() ?? 2;

    final sugarLow = _preSugar != null && _preSugar! < 100;
    final sugarHigh = _preSugar != null && _preSugar! >= 250;
    final mm = (_secondsLeft ~/ 60).toString().padLeft(2, '0');
    final ss = (_secondsLeft % 60).toString().padLeft(2, '0');

    return SafeArea(
      top: false,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(16, 14, 16, 72),
        children: [
          const Text('Mover — Guided Exercise', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
        const SizedBox(height: 10),

        // Progress Rings Row
        Row(
          children: [
            Expanded(
              child: Card(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    children: [
                      SizedBox(
                        height: 64,
                        width: 64,
                        child: CircularProgressIndicator(
                          value: (weeklyMin / (targetMin == 0 ? 150 : targetMin)).clamp(0.0, 1.0),
                          strokeWidth: 7,
                          color: GlyTheme.emerald,
                          backgroundColor: Theme.of(context).dividerColor,
                        ),
                      ),
                      const SizedBox(height: 8),
                      Text('$weeklyMin / $targetMin min', style: const TextStyle(fontWeight: FontWeight.w800)),
                      Text('Weekly Aerobic', style: Theme.of(context).textTheme.bodySmall),
                    ],
                  ),
                ),
              ),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Card(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    children: [
                      SizedBox(
                        height: 64,
                        width: 64,
                        child: CircularProgressIndicator(
                          value: (resCount / (resTarget == 0 ? 2 : resTarget)).clamp(0.0, 1.0),
                          strokeWidth: 7,
                          color: GlyTheme.coral,
                          backgroundColor: Theme.of(context).dividerColor,
                        ),
                      ),
                      const SizedBox(height: 8),
                      Text('$resCount / $resTarget', style: const TextStyle(fontWeight: FontWeight.w800)),
                      Text('Strength Sessions', style: Theme.of(context).textTheme.bodySmall),
                    ],
                  ),
                ),
              ),
            ),
          ],
        ),

        const SizedBox(height: 10),
        // Step 1: Pre-Workout Sugar Check
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text('Step 1: Pre-Workout Sugar Check', style: TextStyle(fontWeight: FontWeight.w700)),
                const SizedBox(height: 8),
                TextField(
                  controller: _preSugarCtrl,
                  keyboardType: TextInputType.number,
                  onChanged: (v) => setState(() => _preSugar = double.tryParse(v.trim())),
                  decoration: const InputDecoration(
                    labelText: 'Current glucose (mg/dL)',
                    border: OutlineInputBorder(),
                    isDense: true,
                  ),
                ),
                if (_preSugar != null) ...[
                  const SizedBox(height: 8),
                  Text(
                    sugarLow
                        ? 'Below 100 mg/dL: Eat a 15g fast carb snack and recheck before starting.'
                        : (sugarHigh
                            ? '250 mg/dL or higher: Skip brisk cardio; choose Gentle Seated Mobility only & hydrate.'
                            : 'Safe zone (100–249 mg/dL): Cleared to start your guided timer.'),
                    style: TextStyle(
                      fontSize: 12.5,
                      fontWeight: FontWeight.w600,
                      color: sugarLow ? GlyTheme.amber : (sugarHigh ? GlyTheme.coral : GlyTheme.emerald),
                    ),
                  ),
                ],
              ],
            ),
          ),
        ),

        const SizedBox(height: 10),

        // Step 2: Personalized Routines + Live Timer
        const Text('Step 2: Pick a Session', style: TextStyle(fontWeight: FontWeight.w700)),
        const SizedBox(height: 8),
        if (_loading && _routines.isEmpty)
          const Padding(
            padding: EdgeInsets.symmetric(vertical: 24),
            child: Center(child: CircularProgressIndicator(color: GlyTheme.coral)),
          )
        else if (_error != null && _routines.isEmpty)
          Card(
            child: ListTile(
              title: Text(_error!),
              trailing: TextButton(onPressed: _load, child: const Text('Retry')),
            ),
          )
        else
        ..._routines.map((r) {
          final isSel = _selected?['id'] == r['id'];
          final disabled = sugarHigh && r['id'] != 'stretch';
          final intensity = (r['intensity'] ?? 'moderate').toString();
          return Card(
            margin: const EdgeInsets.only(bottom: 8),
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(16),
              side: BorderSide(color: isSel ? GlyTheme.coral : Theme.of(context).dividerColor, width: isSel ? 1.8 : 1),
            ),
            child: ListTile(
              dense: true,
              enabled: !disabled,
              onTap: disabled ? null : () => _selectRoutine(r),
              title: Text((r['title'] ?? '').toString(), style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 14)),
              subtitle: Text('${r['duration_min']} min · $intensity', style: const TextStyle(fontSize: 12)),
              trailing: Icon(isSel ? Icons.radio_button_checked : Icons.radio_button_off,
                  color: isSel ? GlyTheme.coral : null, size: 20),
            ),
          );
        }),

        if (_selected != null) ...[
          const SizedBox(height: 10),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                children: [
                  Text((_selected!['title'] ?? '').toString(), style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w800)),
                  const SizedBox(height: 10),
                  Text('$mm:$ss', style: const TextStyle(fontSize: 44, fontWeight: FontWeight.w800, fontFeatures: [FontFeature.tabularFigures()])),
                  const SizedBox(height: 12),
                  Row(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      FilledButton.icon(
                        style: FilledButton.styleFrom(backgroundColor: GlyTheme.coral),
                        onPressed: (_preSugar == null || sugarLow) ? null : _toggleTimer,
                        icon: Icon(_running ? Icons.pause : Icons.play_arrow, color: Colors.white),
                        label: Text(_running ? 'Pause' : 'Start', style: const TextStyle(color: Colors.white)),
                      ),
                      const SizedBox(width: 12),
                      FilledButton.icon(
                        style: FilledButton.styleFrom(backgroundColor: GlyTheme.emerald),
                        onPressed: _saving ? null : _finishAndSave,
                        icon: const Icon(Icons.check_circle, color: Colors.white),
                        label: Text(_saving ? 'Saving...' : 'Finish & Save', style: const TextStyle(color: Colors.white)),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        ],
      ],
      ),
    );
  }
}
