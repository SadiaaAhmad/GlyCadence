import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import '../services/api_client.dart';
import '../services/notification_service.dart';
import '../theme.dart';
import '../widgets/ui_states.dart';

class TodayScreen extends StatefulWidget {
  final GlyApiClient api;
  final String patientId;
  final String patientName;
  final ValueChanged<int>? onNavigateTab;

  const TodayScreen({
    super.key,
    required this.api,
    required this.patientId,
    required this.patientName,
    this.onNavigateTab,
  });

  @override
  State<TodayScreen> createState() => _TodayScreenState();
}

class _TodayScreenState extends State<TodayScreen> {
  Map<String, dynamic>? _overview;
  Map<String, dynamic>? _readings;
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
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
        setState(() => _error = 'Could not reach server. Check your connection and try again.');
      }
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _openCheckInSheet() async {
    String slot = DateTime.now().hour < 12 ? 'morning' : (DateTime.now().hour < 18 ? 'midday' : 'night');
    String medsStatus = 'taken';
    final sugarCtrl = TextEditingController();
    final noteCtrl = TextEditingController();
    bool saving = false;

    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(22))),
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheetState) {
          Future<void> save() async {
            final val = double.tryParse(sugarCtrl.text.trim());
            if (val == null || val < 25 || val > 600) {
              showGlyToast(context, 'Enter a valid glucose reading (25–600 mg/dL).', isError: true);
              return;
            }
            setSheetState(() => saving = true);
            try {
              final res = await widget.api.submitDailyPulse(
                widget.patientId,
                slot: slot,
                glucoseMgDl: val,
                medsTakenStatus: medsStatus,
                feelingNote: noteCtrl.text,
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
                  body: 'Hydrate with plain water and contact your doctor if unwell.',
                  urgent: true,
                );
              }
              if (ctx.mounted) Navigator.pop(ctx);
              if (mounted) {
                showGlyToast(context, (res['message'] ?? 'Check-in saved.').toString(), isSuccess: true);
              }
              await _load();
            } catch (e) {
              if (mounted) showGlyToast(context, 'Could not save check-in.', isError: true);
            } finally {
              if (ctx.mounted) setSheetState(() => saving = false);
            }
          }

          return Padding(
            padding: EdgeInsets.fromLTRB(20, 14, 20, MediaQuery.of(ctx).viewInsets.bottom + 20),
            child: SingleChildScrollView(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Center(
                    child: Container(
                      width: 36,
                      height: 4,
                      decoration: BoxDecoration(
                        color: Theme.of(ctx).dividerColor,
                        borderRadius: BorderRadius.circular(2),
                      ),
                    ),
                  ),
                  const SizedBox(height: 14),
                  const Text('Daily Sugar Check-In', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
                  const SizedBox(height: 12),
                  SegmentedButton<String>(
                    segments: const [
                      ButtonSegment(value: 'morning', label: Text('Morning')),
                      ButtonSegment(value: 'midday', label: Text('Mid-Day')),
                      ButtonSegment(value: 'night', label: Text('Night')),
                    ],
                    selected: {slot},
                    onSelectionChanged: (s) => setSheetState(() => slot = s.first),
                  ),
                  const SizedBox(height: 12),
                  Row(
                    children: [
                      Expanded(
                        child: TextField(
                          controller: sugarCtrl,
                          keyboardType: TextInputType.number,
                          autofocus: true,
                          decoration: const InputDecoration(labelText: 'Sugar (mg/dL)'),
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: DropdownButtonFormField<String>(
                          initialValue: medsStatus,
                          decoration: const InputDecoration(labelText: 'Medicines'),
                          items: const [
                            DropdownMenuItem(value: 'taken', child: Text('Taken')),
                            DropdownMenuItem(value: 'delayed', child: Text('Delayed')),
                            DropdownMenuItem(value: 'missed', child: Text('Missed')),
                            DropdownMenuItem(value: 'none', child: Text('None')),
                          ],
                          onChanged: (v) => setSheetState(() => medsStatus = v ?? 'taken'),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  TextField(
                    controller: noteCtrl,
                    decoration: const InputDecoration(labelText: 'How do you feel? (optional)'),
                  ),
                  const SizedBox(height: 16),
                  Row(
                    children: [
                      Expanded(
                        child: OutlinedButton(
                          onPressed: saving ? null : () => Navigator.pop(ctx),
                          child: const Text('Cancel'),
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        flex: 2,
                        child: FilledButton(
                          style: FilledButton.styleFrom(backgroundColor: GlyTheme.coral),
                          onPressed: saving ? null : save,
                          child: Text(
                            saving ? 'Saving...' : 'Save Check-In',
                            style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700),
                          ),
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          );
        },
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (_loading && _overview == null) {
      return const Center(child: CircularProgressIndicator(color: GlyTheme.coral));
    }
    if (_error != null && _overview == null) {
      return GlyStateView(
        icon: Icons.wifi_off_rounded,
        title: 'Connection Issue',
        subtitle: _error!,
        actionLabel: 'Retry',
        onAction: _load,
      );
    }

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
    final nextUp = ((_overview?['next_up'] as List<dynamic>?) ?? []).cast<Map<String, dynamic>>();

    return RefreshIndicator(
      onRefresh: _load,
      color: GlyTheme.coral,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 24),
        children: [
          // Clean Greeting
          Text(
            'Hi, ${widget.patientName.split(" ").first}',
            style: Theme.of(context).textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w800),
          ),
          const SizedBox(height: 2),
          Text(
            (_overview?['greeting_line'] ?? 'Your daily summary at a glance.').toString(),
            style: Theme.of(context).textTheme.bodySmall,
          ),
          const SizedBox(height: 16),

          // Glucose Hero Card (Above the Fold)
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
                                style: const TextStyle(fontSize: 40, fontWeight: FontWeight.w800),
                              ),
                              const SizedBox(width: 6),
                              Text('mg/dL', style: Theme.of(context).textTheme.bodySmall),
                            ],
                          ),
                        ],
                      ),
                      if (tir != null)
                        Container(
                          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
                          decoration: BoxDecoration(
                            color: GlyTheme.emerald.withValues(alpha: 0.14),
                            borderRadius: BorderRadius.circular(20),
                          ),
                          child: Text(
                            '$tir% in range',
                            style: const TextStyle(color: GlyTheme.emerald, fontWeight: FontWeight.w700, fontSize: 12.5),
                          ),
                        ),
                    ],
                  ),
                  const SizedBox(height: 14),
                  SizedBox(
                    height: 150,
                    child: spots.isEmpty
                        ? Center(
                            child: Text(
                              'No readings yet today. Tap "Log Sugar" below.',
                              style: Theme.of(context).textTheme.bodySmall,
                            ),
                          )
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
                                    color: GlyTheme.emerald.withValues(alpha: 0.12),
                                  ),
                                ],
                              ),
                              lineBarsData: [
                                LineChartBarData(
                                  spots: spots,
                                  isCurved: true,
                                  color: GlyTheme.coral,
                                  barWidth: 2.8,
                                  dotData: const FlDotData(show: true),
                                  belowBarData: BarAreaData(
                                    show: true,
                                    color: GlyTheme.coral.withValues(alpha: 0.10),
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

          // Quick Actions
          SizedBox(
            width: double.infinity,
            height: 46,
            child: FilledButton.icon(
              style: FilledButton.styleFrom(backgroundColor: GlyTheme.coral, foregroundColor: Colors.white),
              onPressed: _openCheckInSheet,
              icon: const Icon(Icons.add_circle_outline, size: 19),
              label: const Text('Log Sugar', style: TextStyle(fontWeight: FontWeight.w700, fontSize: 14.5)),
            ),
          ),
          const SizedBox(height: 8),
          Row(
            children: [
              Expanded(
                child: SizedBox(
                  height: 42,
                  child: OutlinedButton.icon(
                    onPressed: () => widget.onNavigateTab?.call(1),
                    icon: const Icon(Icons.mic_none, size: 18),
                    label: const Text('Ask Cadie', style: TextStyle(fontWeight: FontWeight.w600, fontSize: 13)),
                  ),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: SizedBox(
                  height: 42,
                  child: OutlinedButton.icon(
                    onPressed: () => widget.onNavigateTab?.call(2),
                    icon: const Icon(Icons.restaurant_outlined, size: 18),
                    label: const Text('Meals', style: TextStyle(fontWeight: FontWeight.w600, fontSize: 13)),
                  ),
                ),
              ),
            ],
          ),

          const SizedBox(height: 20),

          // Up Next Today
          const GlySectionHeader(title: 'Up Next Today'),
          if (nextUp.isEmpty)
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Text(
                  'All caught up for now. Pull down to refresh.',
                  style: Theme.of(context).textTheme.bodySmall,
                ),
              ),
            )
          else
            ...nextUp.take(4).map(
                  (item) => Padding(
                    padding: const EdgeInsets.only(bottom: 8),
                    child: Card(
                      child: ListTile(
                        dense: true,
                        leading: const Icon(Icons.schedule, color: GlyTheme.coral, size: 20),
                        title: Text(
                          '${item['slot']}: ${item['title']}',
                          style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13.5),
                        ),
                        subtitle: Text((item['window'] ?? '').toString(), style: const TextStyle(fontSize: 12)),
                      ),
                    ),
                  ),
                ),
        ],
      ),
    );
  }
}
