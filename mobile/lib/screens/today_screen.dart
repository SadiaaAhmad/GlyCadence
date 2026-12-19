import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import '../services/api_client.dart';
import '../services/notification_service.dart';
import '../services/voice_service.dart';
import '../theme.dart';
import '../widgets/ui_states.dart';
import 'care_hub_screen.dart';
import 'meal_detail_screen.dart';

class TodayScreen extends StatefulWidget {
  final GlyApiClient api;
  final VoiceService voice;
  final String patientId;
  final String patientName;
  final ValueChanged<int>? onNavigateTab;
  final ValueChanged<String>? onAskCadie;
  final VoidCallback? onDataLogged;

  const TodayScreen({
    super.key,
    required this.api,
    required this.voice,
    required this.patientId,
    required this.patientName,
    this.onNavigateTab,
    this.onAskCadie,
    this.onDataLogged,
  });

  @override
  State<TodayScreen> createState() => _TodayScreenState();
}

class _TodayScreenState extends State<TodayScreen> {
  Map<String, dynamic>? _overview;
  Map<String, dynamic>? _readings;
  Map<String, dynamic>? _mealPlan;
  DateTime _selectedDate = DateTime.now();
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
        widget.api.getGlucoseReadings(widget.patientId, days: 7),
      ]);
      if (!mounted) return;
      setState(() {
        _overview = results[0];
        _readings = results[1];
      });
      // Warm meal plan silently in the background without blocking Today
      widget.api.getMealPlan(widget.patientId).then((p) {
        if (mounted) setState(() => _mealPlan = p);
      }).catchError((_) {});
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
              widget.onDataLogged?.call();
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
    final allPoints = ((_readings?['readings'] as List<dynamic>?) ?? []).cast<Map<String, dynamic>>();
    final now = DateTime.now();
    final isSelectedToday = _selectedDate.year == now.year &&
        _selectedDate.month == now.month &&
        _selectedDate.day == now.day;

    final dayPoints = allPoints.where((pt) {
      final raw = (pt['recorded_at'] ?? '').toString();
      final dt = DateTime.tryParse(raw)?.toLocal();
      if (dt == null) return false;
      return dt.year == _selectedDate.year && dt.month == _selectedDate.month && dt.day == _selectedDate.day;
    }).toList();

    // When viewing Today, keep the rolling recent trend (so logging a new reading appends to previous points instead of wiping them).
    // When tapping a past calendar date, filter strictly to that date's readings.
    final recentPts = isSelectedToday
        ? (allPoints.length > 30 ? allPoints.sublist(allPoints.length - 30) : allPoints)
        : (dayPoints.length > 30 ? dayPoints.sublist(dayPoints.length - 30) : dayPoints);

    final spots = <FlSpot>[];
    for (var i = 0; i < recentPts.length; i++) {
      final v = (recentPts[i]['glucose_mg_dl'] as num?)?.toDouble();
      if (v != null) spots.add(FlSpot(i.toDouble(), v));
    }
    final peakVal = spots.fold<double>(220.0, (m, s) => s.y > m ? s.y : m);
    final chartMaxY = (((peakVal / 50).ceil() * 50) + 50).toDouble().clamp(250.0, 600.0);
    final yInterval = chartMaxY > 350 ? 100.0 : 50.0;

    final latest = recentPts.isNotEmpty
        ? recentPts.last['glucose_mg_dl']
        : (isSelectedToday ? (hero['latest_mg_dl'] ?? _readings?['latest_glucose_mg_dl']) : null);
    final tir = recentPts.isNotEmpty
        ? ((recentPts.where((p) {
                  final v = (p['glucose_mg_dl'] as num?)?.toDouble() ?? 0;
                  return v >= 70 && v <= 180;
                }).length *
                100) /
            recentPts.length)
            .round()
        : (isSelectedToday ? hero['tir_pct'] : null);
    final nextUp = ((_overview?['next_up'] as List<dynamic>?) ?? []).cast<Map<String, dynamic>>();

    final isDark = Theme.of(context).brightness == Brightness.dark;
    final weekStart = now.subtract(Duration(days: now.weekday - 1));
    const dayLetters = ['M', 'T', 'W', 'T', 'F', 'S', 'S'];

    return RefreshIndicator(
      onRefresh: _load,
      color: GlyTheme.coral,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(16, 10, 16, 72),
        children: [
          // Clean Greeting
          Text(
            'Hi, ${widget.patientName.split(" ").first}',
            style: Theme.of(context).textTheme.headlineSmall,
          ),
          const SizedBox(height: 2),
          Text(
            (_overview?['greeting_line'] ?? 'Your daily summary at a glance.').toString(),
            style: Theme.of(context).textTheme.bodySmall,
          ),
          const SizedBox(height: 14),

          // Clickable 7-Day Week Strip
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: List.generate(7, (i) {
              final d = weekStart.add(Duration(days: i));
              final isSelected = d.year == _selectedDate.year && d.month == _selectedDate.month && d.day == _selectedDate.day;
              return GestureDetector(
                onTap: () => setState(() => _selectedDate = d),
                child: Container(
                  width: 44,
                  padding: const EdgeInsets.symmetric(vertical: 8),
                  decoration: BoxDecoration(
                    color: isSelected ? (isDark ? GlyTheme.coral : GlyTheme.lightInk) : Colors.transparent,
                    borderRadius: BorderRadius.circular(18),
                  ),
                  child: Column(
                    children: [
                      Text(
                        dayLetters[i],
                        style: TextStyle(
                          fontSize: 11,
                          fontWeight: FontWeight.w600,
                          color: isSelected ? Colors.white70 : Theme.of(context).textTheme.bodySmall?.color,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        '${d.day}',
                        style: TextStyle(
                          fontSize: 14,
                          fontWeight: FontWeight.w800,
                          color: isSelected ? Colors.white : null,
                        ),
                      ),
                    ],
                  ),
                ),
              );
            }),
          ),
          const SizedBox(height: 14),

          // 2-Column Pastel Stat Tiles (inspired by minimal editorial UI)
          Row(
            children: [
              Expanded(
                child: Container(
                  padding: const EdgeInsets.all(16),
                  decoration: BoxDecoration(
                    color: isDark ? GlyTheme.darkCard : GlyTheme.mintTint,
                    borderRadius: BorderRadius.circular(22),
                    border: isDark ? Border.all(color: GlyTheme.darkBorder) : null,
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Icon(Icons.water_drop_rounded, size: 16, color: GlyTheme.emerald),
                          const SizedBox(width: 6),
                          Text('Latest Sugar', style: Theme.of(context).textTheme.bodySmall),
                        ],
                      ),
                      const SizedBox(height: 8),
                      Row(
                        crossAxisAlignment: CrossAxisAlignment.baseline,
                        textBaseline: TextBaseline.alphabetic,
                        children: [
                          Text(
                            latest != null ? '${(latest as num).round()}' : '—',
                            style: const TextStyle(fontSize: 32, fontWeight: FontWeight.w800, letterSpacing: -0.8),
                          ),
                          const SizedBox(width: 4),
                          Text('mg/dL', style: Theme.of(context).textTheme.bodySmall),
                        ],
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Container(
                  padding: const EdgeInsets.all(16),
                  decoration: BoxDecoration(
                    color: isDark ? GlyTheme.darkCard : GlyTheme.peachTint,
                    borderRadius: BorderRadius.circular(22),
                    border: isDark ? Border.all(color: GlyTheme.darkBorder) : null,
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Icon(Icons.track_changes_rounded, size: 16, color: GlyTheme.coral),
                          const SizedBox(width: 6),
                          Text('In Target', style: Theme.of(context).textTheme.bodySmall),
                        ],
                      ),
                      const SizedBox(height: 8),
                      Row(
                        crossAxisAlignment: CrossAxisAlignment.baseline,
                        textBaseline: TextBaseline.alphabetic,
                        children: [
                          Text(
                            tir != null ? '$tir%' : '—',
                            style: const TextStyle(fontSize: 32, fontWeight: FontWeight.w800, letterSpacing: -0.8),
                          ),
                          const SizedBox(width: 4),
                          Text('70–180', style: Theme.of(context).textTheme.bodySmall),
                        ],
                      ),
                    ],
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),

          // Glucose Curve Card
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      const Text('24h Glucose Trend', style: TextStyle(fontWeight: FontWeight.w700, fontSize: 14)),
                      Text('Target 70–180', style: Theme.of(context).textTheme.bodySmall),
                    ],
                  ),
                  const SizedBox(height: 12),
                  SizedBox(
                    height: 140,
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
                              maxY: chartMaxY,
                              clipData: const FlClipData.all(),
                              lineTouchData: LineTouchData(
                                handleBuiltInTouches: true,
                                touchTooltipData: LineTouchTooltipData(
                                  tooltipMargin: 42,
                                  fitInsideHorizontally: true,
                                  fitInsideVertically: true,
                                  getTooltipItems: (touchedSpots) => touchedSpots
                                      .map(
                                        (s) => LineTooltipItem(
                                          '${s.y.round()} mg/dL',
                                          const TextStyle(
                                            color: Colors.white,
                                            fontWeight: FontWeight.w800,
                                            fontSize: 12.5,
                                          ),
                                        ),
                                      )
                                      .toList(),
                                ),
                              ),
                              gridData: FlGridData(
                                show: true,
                                drawVerticalLine: false,
                                horizontalInterval: yInterval,
                              ),
                              titlesData: FlTitlesData(
                                topTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
                                rightTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
                                bottomTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
                                leftTitles: AxisTitles(
                                  sideTitles: SideTitles(
                                    showTitles: true,
                                    reservedSize: 40,
                                    interval: yInterval,
                                    getTitlesWidget: (val, meta) {
                                      if (val % yInterval != 0) return const SizedBox.shrink();
                                      return Padding(
                                        padding: const EdgeInsets.only(right: 6),
                                        child: Text(
                                          '${val.toInt()}',
                                          style: Theme.of(context).textTheme.bodySmall?.copyWith(fontSize: 11),
                                          textAlign: TextAlign.right,
                                        ),
                                      );
                                    },
                                  ),
                                ),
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
                    onPressed: () => widget.onAskCadie?.call(
                      'Explain my recent glucose trend, highs and lows, and what I should focus on today.',
                    ),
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
                        trailing: const Icon(Icons.chevron_right, size: 18),
                        onTap: () {
                          final slotRaw = (item['slot'] ?? '').toString().toLowerCase();
                          if (slotRaw.contains('wellbeing')) {
                            Navigator.push(
                              context,
                              MaterialPageRoute(
                                builder: (_) => WellbeingPage(
                                  api: widget.api,
                                  voice: widget.voice,
                                  patientId: widget.patientId,
                                ),
                              ),
                            );
                            return;
                          }
                          if (slotRaw.contains('medicine')) {
                            Navigator.push(
                              context,
                              MaterialPageRoute(
                                builder: (_) => MedicinesPage(
                                  api: widget.api,
                                  voice: widget.voice,
                                  patientId: widget.patientId,
                                ),
                              ),
                            );
                            return;
                          }
                          // Directly open the EXACT personalized meal from My Plan
                          final inlineRecipe = item['recipe'];
                          if (inlineRecipe is Map<String, dynamic>) {
                            Navigator.push(
                              context,
                              MaterialPageRoute(
                                builder: (_) => MealDetailScreen(baseUrl: widget.api.baseUrl, recipe: inlineRecipe),
                              ),
                            );
                            return;
                          }
                          final cleanSlot = slotRaw.replaceFirst('next ', '').trim();
                          final slots = ((_mealPlan?['slots'] as List<dynamic>?) ?? []).cast<Map<String, dynamic>>();
                          final matchedSlot = slots.cast<Map<String, dynamic>?>().firstWhere(
                                (s) => (s?['slot'] ?? '').toString().toLowerCase() == cleanSlot,
                                orElse: () => null,
                              );
                          final recs = (matchedSlot?['recommended_recipes'] as List<dynamic>? ?? []).cast<Map<String, dynamic>>();
                          if (recs.isNotEmpty) {
                            Navigator.push(
                              context,
                              MaterialPageRoute(
                                builder: (_) => MealDetailScreen(baseUrl: widget.api.baseUrl, recipe: recs.first),
                              ),
                            );
                          } else {
                            widget.onNavigateTab?.call(2);
                          }
                        },
                      ),
                    ),
                  ),
                ),
        ],
      ),
    );
  }
}
