import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import '../services/api_client.dart';
import '../services/notification_service.dart';
import '../theme.dart';

class TodayScreen extends StatefulWidget {
  final GlyApiClient api;
  final String patientId;
  final String patientName;

  const TodayScreen({super.key, required this.api, required this.patientId, required this.patientName});

  @override
  State<TodayScreen> createState() => _TodayScreenState();
}

class _TodayScreenState extends State<TodayScreen> {
  Map<String, dynamic>? _overview;
  Map<String, dynamic>? _readings;
  bool _loading = true;
  bool _savingPulse = false;
  String? _pulseFeedback;

  String _slot = DateTime.now().hour < 12 ? 'morning' : (DateTime.now().hour < 18 ? 'midday' : 'night');
  String _medsStatus = 'taken';
  final _sugarCtrl = TextEditingController();
  final _noteCtrl = TextEditingController();

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _sugarCtrl.dispose();
    _noteCtrl.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final results = await Future.wait([
        widget.api.getTodayOverview(widget.patientId),
        widget.api.getGlucoseReadings(widget.patientId, days: 1),
      ]);
      if (!mounted) return;
      setState(() {
        _overview = results[0];
        _readings = results[1];
      });
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Load error: $e')));
      }
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _savePulse() async {
    final val = double.tryParse(_sugarCtrl.text.trim());
    if (val == null || val < 25 || val > 600) {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Enter a valid glucose reading (25–600 mg/dL).')));
      return;
    }
    setState(() => _savingPulse = true);
    try {
      final res = await widget.api.submitDailyPulse(
        widget.patientId,
        slot: _slot,
        glucoseMgDl: val,
        medsTakenStatus: _medsStatus,
        feelingNote: _noteCtrl.text,
      );
      if (val < 70) {
        await NotificationService.instance.showInstantAlert(
          id: 901,
          title: 'Low Sugar Alert (${val.round()} mg/dL)',
          body: 'Follow the 15-15 rule: take 15g fast sugar and recheck in 15 minutes.',
          urgent: true,
        );
      } else if (val >= 250) {
        await NotificationService.instance.showInstantAlert(
          id: 902,
          title: 'High Sugar Alert (${val.round()} mg/dL)',
          body: 'Do NOT take fast sugar. Hydrate with plain water and contact your doctor if unwell.',
          urgent: true,
        );
      }
      setState(() {
        _pulseFeedback = (res['message'] ?? 'Saved check-in.').toString();
        _sugarCtrl.clear();
        _noteCtrl.clear();
      });
      await _load();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Error: $e')));
      }
    } finally {
      if (mounted) setState(() => _savingPulse = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final hero = (_overview?['hero'] as Map<String, dynamic>?) ?? {};
    final latest = hero['latest_mg_dl'] ?? _readings?['latest_glucose_mg_dl'];
    final tir = hero['tir_pct'];
    final points = ((_readings?['readings'] as List<dynamic>?) ?? []).cast<Map<String, dynamic>>();
    final recentPts = points.length > 30 ? points.sublist(points.length - 30) : points;
    final spots = <FlSpot>[];
    for (var i = 0; i < recentPts.length; i++) {
      final v = (recentPts[i]['glucose_mg_dl'] as num?)?.toDouble();
      if (v != null) spots.add(FlSpot(i.toDouble(), v));
    }

    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Text(
            'Hello, ${widget.patientName.split(" ").first}',
            style: Theme.of(context).textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w800),
          ),
          const SizedBox(height: 4),
          Text(
            (_overview?['greeting_line'] ?? (_loading ? 'Loading your day...' : 'Your glucose & care summary is ready.')).toString(),
            style: Theme.of(context).textTheme.bodyMedium,
          ),
          const SizedBox(height: 14),

          // Compulsory Daily Pulse Card
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text('Daily Compulsory Check-In', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
                  const SizedBox(height: 4),
                  Text('Morning · Mid-Day · Night glucose, meds & mood',
                      style: Theme.of(context).textTheme.bodySmall),
                  const SizedBox(height: 12),
                  SegmentedButton<String>(
                    segments: const [
                      ButtonSegment(value: 'morning', label: Text('Morning')),
                      ButtonSegment(value: 'midday', label: Text('Mid-Day')),
                      ButtonSegment(value: 'night', label: Text('Night')),
                    ],
                    selected: {_slot},
                    onSelectionChanged: (s) => setState(() => _slot = s.first),
                  ),
                  const SizedBox(height: 12),
                  Row(
                    children: [
                      Expanded(
                        child: TextField(
                          controller: _sugarCtrl,
                          keyboardType: TextInputType.number,
                          decoration: const InputDecoration(
                            labelText: 'Sugar (mg/dL)',
                            border: OutlineInputBorder(),
                            isDense: true,
                          ),
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: DropdownButtonFormField<String>(
                          initialValue: _medsStatus,
                          decoration: const InputDecoration(
                            labelText: 'Medicines',
                            border: OutlineInputBorder(),
                            isDense: true,
                          ),
                          items: const [
                            DropdownMenuItem(value: 'taken', child: Text('Taken')),
                            DropdownMenuItem(value: 'delayed', child: Text('Delayed')),
                            DropdownMenuItem(value: 'missed', child: Text('Missed')),
                            DropdownMenuItem(value: 'none', child: Text('None')),
                          ],
                          onChanged: (v) => setState(() => _medsStatus = v ?? 'taken'),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  TextField(
                    controller: _noteCtrl,
                    decoration: const InputDecoration(
                      labelText: 'How did you feel today / after eating?',
                      border: OutlineInputBorder(),
                      isDense: true,
                    ),
                  ),
                  const SizedBox(height: 12),
                  SizedBox(
                    width: double.infinity,
                    child: FilledButton(
                      style: FilledButton.styleFrom(backgroundColor: GlyTheme.coral),
                      onPressed: _savingPulse ? null : _savePulse,
                      child: Text(_savingPulse ? 'Saving...' : 'Save Check-In',
                          style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700)),
                    ),
                  ),
                  if (_pulseFeedback != null) ...[
                    const SizedBox(height: 8),
                    Text(_pulseFeedback!, style: const TextStyle(color: GlyTheme.emerald, fontWeight: FontWeight.w600, fontSize: 12.5)),
                  ],
                ],
              ),
            ),
          ),

          const SizedBox(height: 14),

          // Latest Glucose & Chart Card
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text('Latest Glucose', style: Theme.of(context).textTheme.bodySmall),
                          Row(
                            crossAxisAlignment: CrossAxisAlignment.baseline,
                            textBaseline: TextBaseline.alphabetic,
                            children: [
                              Text(
                                latest != null ? '${(latest as num).round()}' : '—',
                                style: const TextStyle(fontSize: 42, fontWeight: FontWeight.w800),
                              ),
                              const SizedBox(width: 6),
                              Text('mg/dL', style: Theme.of(context).textTheme.bodySmall),
                            ],
                          ),
                        ],
                      ),
                      if (tir != null)
                        Chip(
                          label: Text('In target: $tir%', style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 12)),
                          backgroundColor: GlyTheme.emerald.withValues(alpha: 0.16),
                        ),
                    ],
                  ),
                  const SizedBox(height: 14),
                  SizedBox(
                    height: 170,
                    child: spots.isEmpty
                        ? const Center(child: Text('Log a Daily Pulse reading to see your glucose curve.'))
                        : LineChart(
                            LineChartData(
                              minY: 50,
                              maxY: 260,
                              gridData: const FlGridData(show: true, drawVerticalLine: false),
                              titlesData: const FlTitlesData(
                                topTitles: AxisTitles(sideTitles: SideTitles(showTitles: false)),
                                rightTitles: AxisTitles(sideTitles: SideTitles(showTitles: false)),
                                bottomTitles: AxisTitles(sideTitles: SideTitles(showTitles: false)),
                              ),
                              rangeAnnotations: RangeAnnotations(
                                horizontalRangeAnnotations: [
                                  HorizontalRangeAnnotation(
                                    y1: 70,
                                    y2: 180,
                                    color: GlyTheme.emerald.withValues(alpha: 0.14),
                                  ),
                                ],
                              ),
                              lineBarsData: [
                                LineChartBarData(
                                  spots: spots,
                                  isCurved: true,
                                  color: GlyTheme.coral,
                                  barWidth: 3,
                                  dotData: const FlDotData(show: true),
                                  belowBarData: BarAreaData(
                                    show: true,
                                    color: GlyTheme.coral.withValues(alpha: 0.12),
                                  ),
                                ),
                              ],
                            ),
                          ),
                  ),
                ],
              ),
            ),
          ),

          const SizedBox(height: 14),
          // Next Up Today
          const Text('Next Up Today', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
          const SizedBox(height: 8),
          ...((_overview?['next_up'] as List<dynamic>?) ?? []).cast<Map<String, dynamic>>().map((item) => Card(
                margin: const EdgeInsets.only(bottom: 8),
                child: ListTile(
                  leading: const Icon(Icons.schedule, color: GlyTheme.coral),
                  title: Text('${item['slot']}: ${item['title']}', style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 14)),
                  subtitle: Text((item['window'] ?? '').toString(), style: const TextStyle(fontSize: 12)),
                ),
              )),
        ],
      ),
    );
  }
}
