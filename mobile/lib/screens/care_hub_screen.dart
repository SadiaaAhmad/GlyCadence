import 'package:flutter/material.dart';
import 'package:pdf/pdf.dart';
import 'package:pdf/widgets.dart' as pw;
import 'package:printing/printing.dart';
import '../services/api_client.dart';
import '../services/notification_service.dart';
import '../services/voice_service.dart';
import '../theme.dart';
import '../widgets/ui_states.dart';
import 'meal_detail_screen.dart';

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

  String _initials(String name) {
    final parts = name.trim().split(RegExp(r'\s+'));
    if (parts.isEmpty || parts.first.isEmpty) return 'P';
    if (parts.length == 1) return parts.first[0].toUpperCase();
    return (parts[0][0] + parts[1][0]).toUpperCase();
  }

  Future<void> _confirmLogout(BuildContext context) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Sign Out?'),
        content: const Text('You can sign back in anytime with your email and password.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: GlyTheme.coral),
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Sign Out', style: TextStyle(color: Colors.white)),
          ),
        ],
      ),
    );
    if (ok == true) onLogout();
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 72),
      children: [
        // Profile Card
        Card(
          child: ListTile(
            contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 6),
            leading: CircleAvatar(
              radius: 22,
              backgroundColor: GlyTheme.coral.withValues(alpha: 0.16),
              child: Text(_initials(patientName), style: const TextStyle(color: GlyTheme.coral, fontWeight: FontWeight.w800)),
            ),
            title: Text(patientName, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 15)),
            subtitle: Text('Tap to edit display name', style: Theme.of(context).textTheme.bodySmall),
            trailing: const Icon(Icons.edit_outlined, size: 18),
            onTap: () => _editNameDialog(context),
          ),
        ),
        const SizedBox(height: 18),

        // Care Tools Section
        const GlySectionHeader(title: 'Care Tools'),
        _hubTile(context, Icons.medication_outlined, 'Medicines', 'Dose diary & RAG suggestions', () {
          Navigator.push(context, MaterialPageRoute(builder: (_) => MedicinesPage(api: api, voice: voice, patientId: patientId)));
        }),
        _hubTile(context, Icons.favorite_border, 'Wellbeing', 'Talk to Kindred & log mood', () {
          Navigator.push(context, MaterialPageRoute(builder: (_) => WellbeingPage(api: api, voice: voice, patientId: patientId)));
        }),
        _hubTile(context, Icons.nights_stay_outlined, 'Ramadan Safety', 'Fasting risk & Suhoor/Iftar plan', () {
          Navigator.push(context, MaterialPageRoute(builder: (_) => _RamadanPage(api: api, patientId: patientId)));
        }),
        _hubTile(context, Icons.assignment_outlined, 'Doctor Report', 'Summary & visit questions', () {
          Navigator.push(context, MaterialPageRoute(builder: (_) => _VisitReportPage(api: api, patientId: patientId)));
        }),

        const SizedBox(height: 14),
        const GlySectionHeader(title: 'Settings & Support'),
        Card(
          child: Column(
            children: [
              ListTile(
                dense: true,
                leading: const Icon(Icons.notifications_active_outlined, color: GlyTheme.coral),
                title: const Text('Notifications & Reminders', style: TextStyle(fontWeight: FontWeight.w600)),
                trailing: const Icon(Icons.chevron_right, size: 20),
                onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const _NotificationsPage())),
              ),
              const Divider(height: 1),
              SwitchListTile(
                dense: true,
                title: const Text('Dark Mode', style: TextStyle(fontWeight: FontWeight.w600)),
                secondary: Icon(isDark ? Icons.dark_mode : Icons.light_mode),
                value: isDark,
                onChanged: (_) => onToggleTheme(),
              ),
              const Divider(height: 1),
              _RomanUrduToggleTile(api: api, voice: voice, patientId: patientId),
              const Divider(height: 1),
              ListTile(
                dense: true,
                leading: const Icon(Icons.help_outline),
                title: const Text('Help & FAQ', style: TextStyle(fontWeight: FontWeight.w600)),
                trailing: const Icon(Icons.chevron_right, size: 20),
                onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const _HelpFaqPage())),
              ),
              const Divider(height: 1),
              ListTile(
                dense: true,
                leading: const Icon(Icons.logout, color: GlyTheme.coral),
                title: const Text('Sign Out', style: TextStyle(color: GlyTheme.coral, fontWeight: FontWeight.w700)),
                onTap: () => _confirmLogout(context),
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

class _RomanUrduToggleTile extends StatefulWidget {
  final GlyApiClient api;
  final VoiceService voice;
  final String patientId;
  const _RomanUrduToggleTile({required this.api, required this.voice, required this.patientId});

  @override
  State<_RomanUrduToggleTile> createState() => _RomanUrduToggleTileState();
}

class _RomanUrduToggleTileState extends State<_RomanUrduToggleTile> {
  bool _romanUrdu = false;
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(covariant _RomanUrduToggleTile oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.patientId != oldWidget.patientId) _load();
  }

  Future<void> _load() async {
    try {
      final prefs = await widget.api.getPreferences(widget.patientId);
      final isRu = (prefs['language'] ?? 'en').toString() == 'roman_urdu';
      await widget.voice.setRomanUrdu(isRu);
      if (mounted) {
        setState(() => _romanUrdu = isRu);
      }
    } catch (_) {}
  }

  Future<void> _toggle(bool v) async {
    setState(() {
      _romanUrdu = v;
      _saving = true;
    });
    try {
      await widget.api.updatePreferences(widget.patientId, {'language': v ? 'roman_urdu' : 'en'});
      await widget.voice.setRomanUrdu(v);
      if (mounted) {
        showGlyToast(
          context,
          v ? 'Roman Urdu ON — clear Urdu voice & replies enabled!' : 'Switched back to smooth English voice & replies.',
          isSuccess: true,
        );
      }
    } catch (e) {
      if (mounted) {
        setState(() => _romanUrdu = !v);
        showGlyToast(context, 'Could not save language setting: $e', isError: true);
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return SwitchListTile(
      dense: true,
      title: const Text('Roman Urdu (AI Replies)', style: TextStyle(fontWeight: FontWeight.w600)),
      subtitle: const Text('Cadie & Kindred talk in Urdu (English letters)', style: TextStyle(fontSize: 11.5)),
      secondary: const Icon(Icons.translate_rounded, color: GlyTheme.coral),
      value: _romanUrdu,
      onChanged: _saving ? null : _toggle,
    );
  }
}

class MedicinesPage extends StatefulWidget {
  final GlyApiClient api;
  final VoiceService voice;
  final String patientId;
  const MedicinesPage({super.key, required this.api, required this.voice, required this.patientId});

  @override
  State<MedicinesPage> createState() => _MedicinesPageState();
}

class _MedicinesPageState extends State<MedicinesPage> {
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
          : SafeArea(
              top: false,
              child: ListView(
                padding: const EdgeInsets.fromLTRB(16, 16, 16, 72),
                children: [
                  if (recs.isNotEmpty) ...[
                    ...recs.take(2).map((r) => Card(
                          margin: const EdgeInsets.only(bottom: 10),
                          child: Padding(
                            padding: const EdgeInsets.all(14),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text((r['title'] ?? '').toString(), style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 14)),
                                const SizedBox(height: 4),
                                Text('Discuss: ${r['option_class']}',
                                    style: const TextStyle(color: GlyTheme.coral, fontWeight: FontWeight.w600, fontSize: 12.5)),
                                if ((r['why'] ?? '').toString().isNotEmpty) ...[
                                  const SizedBox(height: 4),
                                  Text((r['why'] ?? '').toString(), style: Theme.of(context).textTheme.bodySmall),
                                ],
                              ],
                            ),
                          ),
                        )),
                    const SizedBox(height: 6),
                  ],
                  ...meds.map((m) => Card(
                        margin: const EdgeInsets.only(bottom: 10),
                        child: Padding(
                          padding: const EdgeInsets.all(14),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text('${m['name']} ${m['dose'] ?? ''}', style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15)),
                              const SizedBox(height: 2),
                              Text('${m['schedule'] ?? ''} · ${m['drug_class'] ?? ''}', style: Theme.of(context).textTheme.bodySmall),
                              const SizedBox(height: 10),
                              Wrap(
                                spacing: 8,
                                children: ['taken', 'delayed', 'skipped']
                                    .map((st) => OutlinedButton(
                                          onPressed: () async {
                                            await widget.api.logMedicine(widget.patientId, m['id'].toString(), st);
                                            if (context.mounted) showGlyToast(context, 'Marked as $st.', isSuccess: true);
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
            ),
    );
  }
}

class WellbeingPage extends StatefulWidget {
  final GlyApiClient api;
  final VoiceService voice;
  final String patientId;
  const WellbeingPage({super.key, required this.api, required this.voice, required this.patientId});

  @override
  State<WellbeingPage> createState() => _WellbeingPageState();
}

class _WellbeingPageState extends State<WellbeingPage> {
  final _ctrl = TextEditingController();
  final _scrollCtrl = ScrollController();
  List<Map<String, dynamic>> _chat = [];
  bool _loading = true;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _loadHistory();
  }

  @override
  void dispose() {
    _ctrl.dispose();
    _scrollCtrl.dispose();
    super.dispose();
  }

  Future<void> _loadHistory() async {
    if (mounted) setState(() => _loading = true);
    try {
      final hist = await widget.api.getWellbeingChatHistory(widget.patientId);
      if (mounted) setState(() => _chat = hist);
      _scrollToBottom();
    } catch (_) {
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  void _scrollToBottom() {
    Future.delayed(const Duration(milliseconds: 120), () {
      if (_scrollCtrl.hasClients) {
        _scrollCtrl.animateTo(
          _scrollCtrl.position.maxScrollExtent,
          duration: const Duration(milliseconds: 220),
          curve: Curves.easeOut,
        );
      }
    });
  }

  Future<void> _confirmClearChat() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Clear Kindred Chat?'),
        content: const Text('This clears your saved Kindred messages. Your wellbeing notes stay saved for your doctor report.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: GlyTheme.coral),
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Clear'),
          ),
        ],
      ),
    );
    if (ok == true) {
      await widget.api.clearWellbeingChatHistory(widget.patientId);
      if (mounted) {
        setState(() => _chat = []);
        showGlyToast(context, 'Kindred chat cleared.', isSuccess: true);
      }
    }
  }

  Future<void> _send() async {
    final txt = _ctrl.text.trim();
    if (txt.isEmpty || _busy) return;
    _ctrl.clear();
    setState(() {
      _chat.add({'role': 'user', 'text': txt});
      _busy = true;
    });
    _scrollToBottom();
    try {
      final res = await widget.api.talkToKindred(widget.patientId, txt);
      if (mounted) {
        setState(() {
          _chat.add({
            'role': 'kindred',
            'text': (res['reply'] ?? '').toString(),
          });
        });
        _scrollToBottom();
      }
    } catch (e) {
      if (mounted) showGlyToast(context, 'Could not reach Kindred: $e', isError: true);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Wellbeing (Kindred)'),
        actions: [
          if (_chat.isNotEmpty)
            IconButton(
              icon: const Icon(Icons.delete_outline, color: GlyTheme.coral),
              tooltip: 'Clear chat history',
              onPressed: _busy ? null : _confirmClearChat,
            ),
        ],
      ),
      body: Column(
        children: [
          if (_loading) const LinearProgressIndicator(color: GlyTheme.coral),
          Expanded(
            child: _chat.isEmpty && !_loading
                ? Center(
                    child: Padding(
                      padding: const EdgeInsets.all(24),
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          const Icon(Icons.favorite_outline, size: 42, color: GlyTheme.coral),
                          const SizedBox(height: 10),
                          const Text('Talk with Kindred', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800)),
                          const SizedBox(height: 6),
                          Text(
                            'Share whatever is on your mind — stress, sleep, anxiety, or how your day feels. Your chat stays saved until you choose to clear it.',
                            textAlign: TextAlign.center,
                            style: Theme.of(context).textTheme.bodySmall,
                          ),
                        ],
                      ),
                    ),
                  )
                : ListView.builder(
                    controller: _scrollCtrl,
                    padding: const EdgeInsets.all(14),
                    itemCount: _chat.length,
                    itemBuilder: (_, idx) {
                      final item = _chat[idx];
                      final isUser = item['role'] == 'user';
                      return Align(
                        alignment: isUser ? Alignment.centerRight : Alignment.centerLeft,
                        child: Container(
                          constraints: BoxConstraints(maxWidth: MediaQuery.of(context).size.width * 0.85),
                          margin: const EdgeInsets.only(bottom: 10),
                          padding: const EdgeInsets.all(13),
                          decoration: BoxDecoration(
                            color: isUser ? GlyTheme.coral : Theme.of(context).cardTheme.color,
                            borderRadius: BorderRadius.circular(15),
                            border: isUser ? null : Border.all(color: Theme.of(context).dividerColor),
                          ),
                          child: Text(
                            item['text'].toString(),
                            style: TextStyle(color: isUser ? Colors.white : null, fontSize: 14, height: 1.4),
                          ),
                        ),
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

  Widget _fastingMealRow(
    BuildContext context,
    String label,
    String name,
    String why,
    String? rawImgUrl,
    List<dynamic> steps,
    String guidance,
  ) {
    final imgUrl = resolveMealImageUrl(api.baseUrl, rawImgUrl);
    return InkWell(
      borderRadius: BorderRadius.circular(12),
      onTap: () => Navigator.push(
        context,
        MaterialPageRoute(
          builder: (_) => MealDetailScreen(
            baseUrl: api.baseUrl,
            recipe: {
              'name': name,
              'image_url': rawImgUrl,
              'fit_note': why,
              'guidance_note': guidance,
              'steps': steps,
            },
          ),
        ),
      ),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 4),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            ClipRRect(
              borderRadius: BorderRadius.circular(12),
              child: imgUrl != null
                  ? Image.network(
                      imgUrl,
                      width: 58,
                      height: 58,
                      fit: BoxFit.cover,
                      errorBuilder: (_, __, ___) => Container(
                        width: 58,
                        height: 58,
                        color: GlyTheme.coral.withValues(alpha: 0.12),
                        child: const Icon(Icons.restaurant, color: GlyTheme.coral, size: 22),
                      ),
                    )
                  : Container(
                      width: 58,
                      height: 58,
                      color: GlyTheme.coral.withValues(alpha: 0.12),
                      child: const Icon(Icons.restaurant, color: GlyTheme.coral, size: 22),
                    ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(label, style: const TextStyle(fontSize: 11.5, fontWeight: FontWeight.w800, color: GlyTheme.coral)),
                  Text(name, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 14)),
                  if (why.isNotEmpty) Text(why, style: Theme.of(context).textTheme.bodySmall),
                ],
              ),
            ),
            const Icon(Icons.chevron_right, size: 18),
          ],
        ),
      ),
    );
  }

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
          return SafeArea(
            top: false,
            child: ListView(
              padding: const EdgeInsets.fromLTRB(16, 16, 16, 72),
              children: [
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'Risk Tier: ${(c['risk_tier'] ?? '').toString().toUpperCase()} (Score: ${c['score']})',
                          style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: GlyTheme.coral),
                        ),
                        if ((c['glucose_summary'] ?? '').toString().isNotEmpty) ...[
                          const SizedBox(height: 4),
                          Text((c['glucose_summary'] ?? '').toString(), style: Theme.of(context).textTheme.bodySmall),
                        ],
                        const Divider(height: 22),
                        _fastingMealRow(
                          context,
                          'SUHOOR · Tap for prep',
                          (c['suhoor_name'] ?? '').toString(),
                          (c['suhoor_why'] ?? '').toString(),
                          c['suhoor_image_url']?.toString(),
                          (c['suhoor_steps'] as List<dynamic>? ?? []),
                          (c['suhoor_guidance'] ?? '').toString(),
                        ),
                        const SizedBox(height: 14),
                        _fastingMealRow(
                          context,
                          'IFTAR · Tap for prep',
                          (c['iftar_name'] ?? '').toString(),
                          (c['iftar_why'] ?? '').toString(),
                          c['iftar_image_url']?.toString(),
                          (c['iftar_steps'] as List<dynamic>? ?? []),
                          (c['iftar_guidance'] ?? '').toString(),
                        ),
                        const Divider(height: 22),
                        const Text('Break-the-Fast Rules', style: TextStyle(fontWeight: FontWeight.w700)),
                        const SizedBox(height: 6),
                        ...((c['break_fast_rules'] as List<dynamic>?) ?? []).take(3).map((r) => Padding(
                              padding: const EdgeInsets.only(bottom: 4),
                              child: Text('• $r', style: const TextStyle(fontSize: 13)),
                            )),
                      ],
                    ),
                  ),
                ),
              ],
            ),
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

  Future<void> _exportPdf(BuildContext context, Map<String, dynamic> r) async {
    final doc = pw.Document();
    final name = (r['display_name'] ?? 'Patient').toString();
    final summary = (r['personal_summary'] as List<dynamic>? ?? []).cast<String>();
    final meds = (r['medications'] as List<dynamic>? ?? []).cast<String>();
    final qs = (r['questions'] as List<dynamic>? ?? []).cast<Map<String, dynamic>>();
    final kindredMap = (r['kindred_insights'] as Map<String, dynamic>?) ?? {};
    final kindredTakeaways = (kindredMap['takeaways'] as List<dynamic>? ?? []).map((e) => e.toString()).toList();
    final ex = (r['exercise_summary'] as Map<String, dynamic>?) ?? {};

    doc.addPage(
      pw.MultiPage(
        pageFormat: PdfPageFormat.a4,
        build: (_) => [
          pw.Text('GlyCadence Doctor Visit Report', style: pw.TextStyle(fontSize: 20, fontWeight: pw.FontWeight.bold)),
          pw.SizedBox(height: 4),
          pw.Text('Patient: $name'),
          pw.Divider(),
          pw.Text('Glucose & Care Overview', style: pw.TextStyle(fontSize: 14, fontWeight: pw.FontWeight.bold)),
          pw.SizedBox(height: 6),
          ...summary.map((s) => pw.Bullet(text: s)),
          if (ex.isNotEmpty) ...[
            pw.SizedBox(height: 8),
            pw.Text(
              'Weekly Exercise: ${ex['weekly_minutes']} / ${ex['target_minutes']} min | Strength: ${ex['resistance_sessions']} / ${ex['resistance_target']}',
              style: pw.TextStyle(fontWeight: pw.FontWeight.bold),
            ),
          ],
          pw.SizedBox(height: 12),
          pw.Text('What Kindred Learned (Emotional & Physical Health)', style: pw.TextStyle(fontSize: 14, fontWeight: pw.FontWeight.bold)),
          pw.SizedBox(height: 6),
          if (kindredTakeaways.isEmpty)
            pw.Text('No wellbeing insights learned yet.')
          else
            ...kindredTakeaways.map((tk) => pw.Bullet(text: tk)),
          if (meds.isNotEmpty) ...[
            pw.SizedBox(height: 12),
            pw.Text('Active Medicines', style: pw.TextStyle(fontSize: 14, fontWeight: pw.FontWeight.bold)),
            pw.SizedBox(height: 6),
            ...meds.map((m) => pw.Bullet(text: m)),
          ],
          if (qs.isNotEmpty) ...[
            pw.SizedBox(height: 12),
            pw.Text('Questions for Your Doctor', style: pw.TextStyle(fontSize: 14, fontWeight: pw.FontWeight.bold)),
            pw.SizedBox(height: 6),
            ...qs.map((q) => pw.Bullet(text: '${q['question']} (Why: ${q['why']})')),
          ],
        ],
      ),
    );
    await Printing.layoutPdf(onLayout: (_) async => doc.save(), name: 'GlyCadence_Visit_Report.pdf');
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<Map<String, dynamic>>(
      future: api.getVisitReport(patientId),
      builder: (context, snap) {
        final r = snap.data;
        final summary = (r?['personal_summary'] as List<dynamic>? ?? []).cast<String>();
        final qs = (r?['questions'] as List<dynamic>? ?? []).cast<Map<String, dynamic>>();
        final kindredMap = (r?['kindred_insights'] as Map<String, dynamic>?) ?? {};
        final kindredTakeaways = (kindredMap['takeaways'] as List<dynamic>? ?? []).map((e) => e.toString()).toList();
        final ex = (r?['exercise_summary'] as Map<String, dynamic>?) ?? {};
        return Scaffold(
          appBar: AppBar(
            title: const Text('Doctor Visit Report'),
            actions: [
              if (r != null)
                IconButton(
                  tooltip: 'Generate PDF',
                  icon: const Icon(Icons.picture_as_pdf_outlined, color: GlyTheme.coral),
                  onPressed: () => _exportPdf(context, r),
                ),
            ],
          ),
          body: r == null
              ? const Center(child: CircularProgressIndicator(color: GlyTheme.coral))
              : SafeArea(
                  top: false,
                  child: ListView(
                    padding: const EdgeInsets.fromLTRB(16, 16, 16, 72),
                    children: [
                      SizedBox(
                        width: double.infinity,
                        height: 46,
                        child: FilledButton.icon(
                          style: FilledButton.styleFrom(backgroundColor: GlyTheme.coral, foregroundColor: Colors.white),
                          onPressed: () => _exportPdf(context, r),
                          icon: const Icon(Icons.picture_as_pdf_outlined, size: 18),
                          label: const Text('Generate PDF Report', style: TextStyle(fontWeight: FontWeight.w700)),
                        ),
                      ),
                      const SizedBox(height: 14),
                      Card(
                        child: Padding(
                          padding: const EdgeInsets.all(14),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              const Text('Recent Overview', style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15)),
                              const SizedBox(height: 8),
                              ...summary.take(4).map((s) => Padding(padding: const EdgeInsets.only(bottom: 6), child: Text('• $s', style: const TextStyle(fontSize: 13)))),
                              if (ex.isNotEmpty) ...[
                                const Divider(height: 16),
                                Text(
                                  'Exercise: ${ex['weekly_minutes']} / ${ex['target_minutes']} min · Strength ${ex['resistance_sessions']} / ${ex['resistance_target']}',
                                  style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13),
                                ),
                              ],
                            ],
                          ),
                        ),
                      ),
                      const SizedBox(height: 14),
                      Card(
                        child: Padding(
                          padding: const EdgeInsets.all(14),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              const Text('What Kindred Learned (Emotional & Physical Health)',
                                  style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15)),
                              const SizedBox(height: 8),
                              if (kindredTakeaways.isEmpty)
                                Text('Talk with Kindred in Wellbeing so your mental & physical insights are summarized here for your doctor.',
                                    style: Theme.of(context).textTheme.bodySmall)
                              else
                                ...kindredTakeaways.map((tk) => Padding(
                                      padding: const EdgeInsets.only(bottom: 8),
                                      child: Text('• $tk', style: const TextStyle(fontSize: 13, height: 1.35)),
                                    )),
                            ],
                          ),
                        ),
                      ),
                      const SizedBox(height: 14),
                      const Text('Questions for Your Doctor', style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15)),
                      const SizedBox(height: 8),
                      ...qs.map((q) => Card(
                            margin: const EdgeInsets.only(bottom: 8),
                            child: ListTile(
                              title: Text((q['question'] ?? '').toString(), style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13.5)),
                              subtitle: Text('${q['why']}', style: const TextStyle(fontSize: 12)),
                            ),
                          )),
                    ],
                  ),
                ),
        );
      },
    );
  }
}

class _NotificationsPage extends StatefulWidget {
  const _NotificationsPage();

  @override
  State<_NotificationsPage> createState() => _NotificationsPageState();
}

class _NotificationsPageState extends State<_NotificationsPage> {
  NotificationPrefs _prefs = const NotificationPrefs();
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final p = await NotificationService.instance.loadPrefs();
    if (mounted) {
      setState(() {
        _prefs = p;
        _loading = false;
      });
    }
  }

  Future<void> _update(NotificationPrefs next) async {
    setState(() => _prefs = next);
    await NotificationService.instance.saveAndApplyPrefs(next);
    if (mounted) {
      showGlyToast(
        context,
        next.enabled ? 'Notification alerts updated.' : 'All notifications turned off.',
        isSuccess: next.enabled,
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Notification Alerts')),
      body: _loading
          ? const Center(child: CircularProgressIndicator(color: GlyTheme.coral))
          : SafeArea(
              top: false,
              child: ListView(
                padding: const EdgeInsets.fromLTRB(16, 16, 16, 48),
                children: [
                  Card(
                    child: SwitchListTile(
                      title: const Text('All Care Notifications', style: TextStyle(fontWeight: FontWeight.w700)),
                      subtitle: const Text('Turn phone notification bar alerts on or off'),
                      activeThumbColor: GlyTheme.coral,
                      value: _prefs.enabled,
                      onChanged: (v) => _update(NotificationPrefs(
                        enabled: v,
                        mealAlerts: _prefs.mealAlerts,
                        sugarMedChecks: _prefs.sugarMedChecks,
                        nightHealthSummary: _prefs.nightHealthSummary,
                      )),
                    ),
                  ),
                  const SizedBox(height: 12),
                  Card(
                    child: Column(
                      children: [
                        SwitchListTile(
                          title: const Text('Meal Alerts', style: TextStyle(fontWeight: FontWeight.w600)),
                          subtitle: const Text('Morning (8:15 AM), Lunch (1:00 PM) & Dinner (7:45 PM)'),
                          activeThumbColor: GlyTheme.coral,
                          value: _prefs.enabled && _prefs.mealAlerts,
                          onChanged: _prefs.enabled
                              ? (v) => _update(NotificationPrefs(
                                    enabled: _prefs.enabled,
                                    mealAlerts: v,
                                    sugarMedChecks: _prefs.sugarMedChecks,
                                    nightHealthSummary: _prefs.nightHealthSummary,
                                  ))
                              : null,
                        ),
                        const Divider(height: 1),
                        SwitchListTile(
                          title: const Text('Sugar & Medicine Checks', style: TextStyle(fontWeight: FontWeight.w600)),
                          subtitle: const Text('Morning (8:00 AM), Mid-Day (1:30 PM) & Evening Meds (8:30 PM)'),
                          activeThumbColor: GlyTheme.coral,
                          value: _prefs.enabled && _prefs.sugarMedChecks,
                          onChanged: _prefs.enabled
                              ? (v) => _update(NotificationPrefs(
                                    enabled: _prefs.enabled,
                                    mealAlerts: _prefs.mealAlerts,
                                    sugarMedChecks: v,
                                    nightHealthSummary: _prefs.nightHealthSummary,
                                  ))
                              : null,
                        ),
                        const Divider(height: 1),
                        SwitchListTile(
                          title: const Text('End-of-Night Health Summary', style: TextStyle(fontWeight: FontWeight.w600)),
                          subtitle: const Text('Nightly 10:00 PM recap & bedtime sugar check'),
                          activeThumbColor: GlyTheme.coral,
                          value: _prefs.enabled && _prefs.nightHealthSummary,
                          onChanged: _prefs.enabled
                              ? (v) => _update(NotificationPrefs(
                                    enabled: _prefs.enabled,
                                    mealAlerts: _prefs.mealAlerts,
                                    sugarMedChecks: _prefs.sugarMedChecks,
                                    nightHealthSummary: v,
                                  ))
                              : null,
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 16),
                  FilledButton.icon(
                    style: FilledButton.styleFrom(backgroundColor: GlyTheme.coral),
                    onPressed: _prefs.enabled
                        ? () async {
                            await NotificationService.instance.showInstantAlert(
                              id: 777,
                              title: 'GlyCadence Check-In',
                              body: 'Time to log your sugar & check today\'s personalized meal plan!',
                            );
                            if (context.mounted) {
                              showGlyToast(context, 'Popup sent to your phone notification bar!', isSuccess: true);
                            }
                          }
                        : null,
                    icon: const Icon(Icons.notifications_active, color: Colors.white),
                    label: const Text('Send Test Popup Now', style: TextStyle(color: Colors.white, fontWeight: FontWeight.w700)),
                  ),
                ],
              ),
            ),
    );
  }
}

class _HelpFaqPage extends StatelessWidget {
  const _HelpFaqPage();

  static const _faqs = [
    (
      'How do I log my daily sugar?',
      'On the Today tab, tap "Log Sugar". Choose Morning, Mid-Day, or Night, enter your glucose reading, mark your medicines, and tap Save.'
    ),
    (
      'How does Voice Chat work?',
      'Open the Ask Cadie tab and tap the microphone icon to speak. Toggle "Voice On" in the top-right to hear Cadie read every reply out loud.'
    ),
    (
      'How do I know if AI advice is reliable?',
      'Every AI recommendation includes a Verification card showing its confidence score, exact clinical sources (ADA/IDF-DAR), and a spoken walkthrough.'
    ),
    (
      'Can I switch between profiles?',
      'Yes — tap the Switch Account icon in the top-right corner of the app bar to switch between your private profile and pre-loaded demo profiles.'
    ),
    (
      'Medical Safety Disclaimer',
      'GlyCadence is a decision-support companion, not a substitute for your doctor. Always confirm medication changes with your clinician.'
    ),
  ];

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Help & FAQ')),
      body: ListView.separated(
        padding: const EdgeInsets.all(16),
        itemCount: _faqs.length,
        separatorBuilder: (_, __) => const SizedBox(height: 8),
        itemBuilder: (context, idx) {
          final (q, a) = _faqs[idx];
          return Card(
            child: ExpansionTile(
              shape: const Border(),
              title: Text(q, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 14)),
              childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 14),
              children: [
                Text(a, style: const TextStyle(fontSize: 13, height: 1.45)),
              ],
            ),
          );
        },
      ),
    );
  }
}
