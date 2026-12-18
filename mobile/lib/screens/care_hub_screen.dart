import 'package:flutter/material.dart';
import '../services/api_client.dart';
import '../services/notification_service.dart';
import '../services/voice_service.dart';
import '../theme.dart';
import '../widgets/verification_card.dart';

class CareHubScreen extends StatelessWidget {
  final GlyApiClient api;
  final VoiceService voice;
  final String patientId;
  final String patientName;
  final bool isDark;
  final VoidCallback onToggleTheme;
  final VoidCallback onLogout;
  final VoidCallback onProfileChanged;

  const CareHubScreen({
    super.key,
    required this.api,
    required this.voice,
    required this.patientId,
    required this.patientName,
    required this.isDark,
    required this.onToggleTheme,
    required this.onLogout,
    required this.onProfileChanged,
  });

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        const Text('Care Tools & Alerts', style: TextStyle(fontSize: 19, fontWeight: FontWeight.w800)),
        const SizedBox(height: 12),
        _hubTile(context, Icons.medication_outlined, 'Medicines (Dose Diary)', 'RAG suggestions, dose tracking & doctor disclaimer', () {
          Navigator.push(context, MaterialPageRoute(builder: (_) => _MedicinesPage(api: api, voice: voice, patientId: patientId)));
        }),
        _hubTile(context, Icons.favorite_border, 'Wellbeing (Talk to Kindred)', 'Mental health & symptom chat saved for your doctor', () {
          Navigator.push(context, MaterialPageRoute(builder: (_) => _WellbeingPage(api: api, voice: voice, patientId: patientId)));
        }),
        _hubTile(context, Icons.nights_stay_outlined, 'Ramadan Fasting Safety', 'Personalized risk check & allergy-safe Suhoor/Iftar', () {
          Navigator.push(context, MaterialPageRoute(builder: (_) => _RamadanPage(api: api, patientId: patientId)));
        }),
        _hubTile(context, Icons.assignment_outlined, 'Doctor Visit Report', 'Glucose, meds, exercise & mental wellbeing summary', () {
          Navigator.push(context, MaterialPageRoute(builder: (_) => _VisitReportPage(api: api, patientId: patientId)));
        }),
        _hubTile(context, Icons.notifications_active_outlined, 'Notification Alerts & Reminders', 'Schedule Morning, Mid-Day, Night & Med alerts', () {
          Navigator.push(context, MaterialPageRoute(builder: (_) => const _NotificationsPage()));
        }),
        const Divider(height: 24),
        Card(
          child: Column(
            children: [
              SwitchListTile(
                title: const Text('Dark Mode', style: TextStyle(fontWeight: FontWeight.w600)),
                secondary: Icon(isDark ? Icons.dark_mode : Icons.light_mode),
                value: isDark,
                onChanged: (_) => onToggleTheme(),
              ),
              ListTile(
                leading: const Icon(Icons.person_outline),
                title: Text(patientName, style: const TextStyle(fontWeight: FontWeight.w600)),
                subtitle: Text('Server: ${api.baseUrl}', style: const TextStyle(fontSize: 12)),
                trailing: const Icon(Icons.edit, size: 18),
                onTap: () => _editNameDialog(context),
              ),
              ListTile(
                leading: const Icon(Icons.logout, color: GlyTheme.coral),
                title: const Text('Sign Out', style: TextStyle(color: GlyTheme.coral, fontWeight: FontWeight.w700)),
                onTap: onLogout,
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _hubTile(BuildContext context, IconData icon, String title, String sub, VoidCallback onTap) {
    return Card(
      margin: const EdgeInsets.only(bottom: 10),
      child: ListTile(
        leading: Icon(icon, color: GlyTheme.coral),
        title: Text(title, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 14.5)),
        subtitle: Text(sub, style: const TextStyle(fontSize: 12)),
        trailing: const Icon(Icons.chevron_right),
        onTap: onTap,
      ),
    );
  }

  Future<void> _editNameDialog(BuildContext context) async {
    final ctrl = TextEditingController(text: patientName);
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Update Your Name'),
        content: TextField(controller: ctrl, decoration: const InputDecoration(border: OutlineInputBorder(), labelText: 'Display Name')),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Save')),
        ],
      ),
    );
    if (ok == true && ctrl.text.trim().isNotEmpty) {
      await api.updatePatientName(patientId, ctrl.text.trim());
      onProfileChanged();
    }
  }
}

class _MedicinesPage extends StatefulWidget {
  final GlyApiClient api;
  final VoiceService voice;
  final String patientId;
  const _MedicinesPage({required this.api, required this.voice, required this.patientId});

  @override
  State<_MedicinesPage> createState() => _MedicinesPageState();
}

class _MedicinesPageState extends State<_MedicinesPage> {
  Map<String, dynamic>? _data;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final d = await widget.api.getMedicinesSummary(widget.patientId);
      if (mounted) setState(() => _data = d);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _addMedDialog() async {
    final nameCtrl = TextEditingController();
    final doseCtrl = TextEditingController(text: '500 mg');
    final schedCtrl = TextEditingController(text: 'With dinner');
    String drugClass = 'Biguanide';
    final saved = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Add Medicine'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            TextField(controller: nameCtrl, decoration: const InputDecoration(labelText: 'Medicine Name', border: OutlineInputBorder())),
            const SizedBox(height: 8),
            TextField(controller: doseCtrl, decoration: const InputDecoration(labelText: 'Dose', border: OutlineInputBorder())),
            const SizedBox(height: 8),
            TextField(controller: schedCtrl, decoration: const InputDecoration(labelText: 'Schedule', border: OutlineInputBorder())),
          ],
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Save')),
        ],
      ),
    );
    if (saved == true && nameCtrl.text.trim().isNotEmpty) {
      await widget.api.addMedicine(
        widget.patientId,
        name: nameCtrl.text.trim(),
        drugClass: drugClass,
        dose: doseCtrl.text.trim(),
        schedule: schedCtrl.text.trim(),
        unitsOnHand: 30,
      );
      await _load();
    }
  }

  @override
  Widget build(BuildContext context) {
    final meds = ((_data?['medications'] as List<dynamic>?) ?? []).cast<Map<String, dynamic>>();
    final recs = ((_data?['agent_recommendations'] as List<dynamic>?) ?? []).cast<Map<String, dynamic>>();
    return Scaffold(
      appBar: AppBar(
        title: const Text('Medicines (Dose Diary)'),
        actions: [IconButton(icon: const Icon(Icons.add), onPressed: _addMedDialog)],
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator(color: GlyTheme.coral))
          : ListView(
              padding: const EdgeInsets.all(16),
              children: [
                ...recs.map((r) => Card(
                      margin: const EdgeInsets.only(bottom: 10),
                      child: Padding(
                        padding: const EdgeInsets.all(14),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text((r['title'] ?? '').toString(), style: const TextStyle(fontWeight: FontWeight.w800)),
                            const SizedBox(height: 4),
                            Text('Discuss: ${r['option_class']}', style: const TextStyle(color: GlyTheme.coral, fontWeight: FontWeight.w600, fontSize: 12.5)),
                            const SizedBox(height: 4),
                            Text((r['why'] ?? '').toString(), style: const TextStyle(fontSize: 12.5)),
                          ],
                        ),
                      ),
                    )),
                VerificationCard(verification: _data?['verification'] as Map<String, dynamic>?, voice: widget.voice),
                const SizedBox(height: 12),
                ...meds.map((m) => Card(
                      margin: const EdgeInsets.only(bottom: 10),
                      child: Padding(
                        padding: const EdgeInsets.all(14),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text('${m['name']} ${m['dose'] ?? ''}', style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15)),
                            Text('${m['schedule'] ?? ''} · ${m['drug_class'] ?? ''}', style: Theme.of(context).textTheme.bodySmall),
                            const SizedBox(height: 6),
                            Text((m['plain_explanation'] ?? '').toString(), style: const TextStyle(fontSize: 12.5)),
                            const SizedBox(height: 10),
                            Wrap(
                              spacing: 8,
                              children: ['taken', 'delayed', 'skipped']
                                  .map((st) => OutlinedButton(
                                        onPressed: () async {
                                          await widget.api.logMedicine(widget.patientId, m['id'].toString(), st);
                                          await _load();
                                        },
                                        child: Text(st[0].toUpperCase() + st.substring(1)),
                                      ))
                                  .toList(),
                            ),
                          ],
                        ),
                      ),
                    )),
              ],
            ),
    );
  }
}

class _WellbeingPage extends StatefulWidget {
  final GlyApiClient api;
  final VoiceService voice;
  final String patientId;
  const _WellbeingPage({required this.api, required this.voice, required this.patientId});

  @override
  State<_WellbeingPage> createState() => _WellbeingPageState();
}

class _WellbeingPageState extends State<_WellbeingPage> {
  final _ctrl = TextEditingController();
  final List<Map<String, dynamic>> _chat = [];
  bool _busy = false;

  Future<void> _send() async {
    final txt = _ctrl.text.trim();
    if (txt.isEmpty || _busy) return;
    _ctrl.clear();
    setState(() {
      _chat.add({'role': 'user', 'text': txt});
      _busy = true;
    });
    try {
      final res = await widget.api.talkToKindred(widget.patientId, txt);
      setState(() {
        _chat.add({
          'role': 'kindred',
          'text': (res['reply'] ?? '').toString(),
          'verification': res['verification'],
        });
      });
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Wellbeing (Kindred)')),
      body: Column(
        children: [
          Expanded(
            child: ListView.builder(
              padding: const EdgeInsets.all(14),
              itemCount: _chat.length,
              itemBuilder: (_, idx) {
                final item = _chat[idx];
                final isUser = item['role'] == 'user';
                return Column(
                  crossAxisAlignment: isUser ? CrossAxisAlignment.end : CrossAxisAlignment.start,
                  children: [
                    Container(
                      margin: const EdgeInsets.only(bottom: 8),
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: isUser ? GlyTheme.coral : Theme.of(context).cardTheme.color,
                        borderRadius: BorderRadius.circular(14),
                      ),
                      child: Text(item['text'].toString(), style: TextStyle(color: isUser ? Colors.white : null)),
                    ),
                    if (!isUser && item['verification'] != null)
                      VerificationCard(verification: item['verification'] as Map<String, dynamic>, voice: widget.voice),
                  ],
                );
              },
            ),
          ),
          if (_busy) const LinearProgressIndicator(color: GlyTheme.coral),
          SafeArea(
            top: false,
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _ctrl,
                      onSubmitted: (_) => _send(),
                      decoration: const InputDecoration(hintText: 'Share how you feel today...', border: OutlineInputBorder(), isDense: true),
                    ),
                  ),
                  const SizedBox(width: 8),
                  IconButton.filled(
                    style: IconButton.styleFrom(backgroundColor: GlyTheme.coral, foregroundColor: Colors.white),
                    onPressed: _busy ? null : _send,
                    icon: const Icon(Icons.send),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _RamadanPage extends StatelessWidget {
  final GlyApiClient api;
  final String patientId;
  const _RamadanPage({required this.api, required this.patientId});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Ramadan Fasting Safety')),
      body: FutureBuilder<Map<String, dynamic>>(
        future: api.getRamadanPlan(patientId),
        builder: (context, snap) {
          if (!snap.hasData) return const Center(child: CircularProgressIndicator(color: GlyTheme.coral));
          final cards = ((snap.data!['roza'] as Map<String, dynamic>?)?['cards'] as List<dynamic>?) ?? [];
          final c = cards.isNotEmpty ? cards.first as Map<String, dynamic> : {};
          return ListView(
            padding: const EdgeInsets.all(16),
            children: [
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('Risk Tier: ${(c['risk_tier'] ?? '').toString().toUpperCase()} (Score: ${c['score']})',
                          style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: GlyTheme.coral)),
                      const SizedBox(height: 10),
                      Text('Suhoor: ${c['suhoor_name'] ?? ''}', style: const TextStyle(fontWeight: FontWeight.w600)),
                      const SizedBox(height: 4),
                      Text('Iftar: ${c['iftar_name'] ?? ''}', style: const TextStyle(fontWeight: FontWeight.w600)),
                      const Divider(height: 20),
                      const Text('Break-the-Fast Rules:', style: TextStyle(fontWeight: FontWeight.w700)),
                      const SizedBox(height: 6),
                      ...((c['break_fast_rules'] as List<dynamic>?) ?? []).map((r) => Padding(
                            padding: const EdgeInsets.only(bottom: 4),
                            child: Text('• $r', style: const TextStyle(fontSize: 13)),
                          )),
                    ],
                  ),
                ),
              ),
            ],
          );
        },
      ),
    );
  }
}

class _VisitReportPage extends StatelessWidget {
  final GlyApiClient api;
  final String patientId;
  const _VisitReportPage({required this.api, required this.patientId});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Doctor Visit Report')),
      body: FutureBuilder<Map<String, dynamic>>(
        future: api.getVisitReport(patientId),
        builder: (context, snap) {
          if (!snap.hasData) return const Center(child: CircularProgressIndicator(color: GlyTheme.coral));
          final r = snap.data!;
          final summary = (r['personal_summary'] as List<dynamic>? ?? []).cast<String>();
          final qs = (r['questions'] as List<dynamic>? ?? []).cast<Map<String, dynamic>>();
          final ex = (r['exercise_summary'] as Map<String, dynamic>?) ?? {};
          return ListView(
            padding: const EdgeInsets.all(16),
            children: [
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text('Recent Overview & Wellbeing', style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15)),
                      const SizedBox(height: 8),
                      ...summary.map((s) => Padding(padding: const EdgeInsets.only(bottom: 6), child: Text('• $s'))),
                      if (ex.isNotEmpty) ...[
                        const Divider(height: 16),
                        Text('Weekly Exercise: ${ex['weekly_minutes']} / ${ex['target_minutes']} min · Strength ${ex['resistance_sessions']} / ${ex['resistance_target']}',
                            style: const TextStyle(fontWeight: FontWeight.w600)),
                      ],
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 12),
              const Text('Questions to Ask Your Doctor', style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15)),
              const SizedBox(height: 8),
              ...qs.map((q) => Card(
                    margin: const EdgeInsets.only(bottom: 8),
                    child: ListTile(
                      title: Text((q['question'] ?? '').toString(), style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13.5)),
                      subtitle: Text('Why: ${q['why']}', style: const TextStyle(fontSize: 12)),
                    ),
                  )),
            ],
          );
        },
      ),
    );
  }
}

class _NotificationsPage extends StatefulWidget {
  const _NotificationsPage();

  @override
  State<_NotificationsPage> createState() => _NotificationsPageState();
}

class _NotificationsPageState extends State<_NotificationsPage> {
  bool _enabled = true;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Notification Alerts')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Card(
            child: SwitchListTile(
              title: const Text('Daily Care Reminders', style: TextStyle(fontWeight: FontWeight.w700)),
              subtitle: const Text('Morning (8:00 AM), Mid-Day (1:30 PM), Evening Meds (8:30 PM), Night (9:30 PM)'),
              value: _enabled,
              onChanged: (v) async {
                setState(() => _enabled = v);
                if (v) {
                  await NotificationService.instance.scheduleDailyCareReminders();
                } else {
                  await NotificationService.instance.cancelAll();
                }
              },
            ),
          ),
          const SizedBox(height: 12),
          FilledButton.icon(
            style: FilledButton.styleFrom(backgroundColor: GlyTheme.coral),
            onPressed: () async {
              await NotificationService.instance.showInstantAlert(
                id: 777,
                title: 'GlyCadence Reminder Active',
                body: 'Daily sugar check-ins & urgent safety alerts are ready on your phone!',
              );
              if (context.mounted) {
                ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Test notification sent!')));
              }
            },
            icon: const Icon(Icons.notifications_active, color: Colors.white),
            label: const Text('Send Test Notification Now', style: TextStyle(color: Colors.white, fontWeight: FontWeight.w700)),
          ),
        ],
      ),
    );
  }
}
