import 'package:flutter/material.dart';
import '../services/voice_service.dart';
import '../theme.dart';

class VerificationCard extends StatefulWidget {
  final Map<String, dynamic>? verification;
  final VoiceService voice;

  const VerificationCard({super.key, required this.verification, required this.voice});

  @override
  State<VerificationCard> createState() => _VerificationCardState();
}

class _VerificationCardState extends State<VerificationCard> {
  bool _expanded = false;
  bool _speaking = false;

  @override
  Widget build(BuildContext context) {
    final ver = widget.verification;
    if (ver == null) return const SizedBox.shrink();

    final status = (ver['verification_status'] ?? 'partially_grounded').toString();
    final label = (ver['status_label'] ?? 'Source Checked').toString();
    final score = ver['reliability_score_pct'] ?? 80;
    final disclaimer = (ver['disclaimer'] ?? '').toString();
    final walkthrough = (ver['voice_walkthrough'] ?? '').toString();
    final citations = (ver['citations'] as List<dynamic>? ?? []).cast<Map<String, dynamic>>();
    final flags = (ver['flags'] as List<dynamic>? ?? []).cast<String>();

    final Color statusColor = status == 'verified'
        ? GlyTheme.emerald
        : (status == 'partially_grounded' ? GlyTheme.amber : GlyTheme.coral);

    return Card(
      margin: const EdgeInsets.only(top: 10),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Wrap(
              spacing: 8,
              runSpacing: 6,
              alignment: WrapAlignment.spaceBetween,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
                  decoration: BoxDecoration(
                    color: statusColor.withValues(alpha: 0.14),
                    borderRadius: BorderRadius.circular(20),
                    border: Border.all(color: statusColor.withValues(alpha: 0.4)),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(status == 'verified' ? Icons.verified_user : Icons.warning_amber_rounded,
                          size: 14, color: statusColor),
                      const SizedBox(width: 5),
                      Flexible(
                        child: Text(
                          '$label · $score%',
                          style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700, color: statusColor),
                        ),
                      ),
                    ],
                  ),
                ),
                Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    if (walkthrough.isNotEmpty)
                      TextButton.icon(
                        style: TextButton.styleFrom(
                          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                          minimumSize: Size.zero,
                          tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                        ),
                        onPressed: () async {
                          if (_speaking) {
                            await widget.voice.stopSpeaking();
                            if (mounted) setState(() => _speaking = false);
                          } else {
                            setState(() => _speaking = true);
                            await widget.voice.speak(walkthrough);
                            if (mounted) setState(() => _speaking = false);
                          }
                        },
                        icon: Icon(_speaking ? Icons.stop_circle : Icons.volume_up, size: 16, color: GlyTheme.coral),
                        label: Text(_speaking ? 'Stop' : 'Explain Out Loud',
                            style: const TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600)),
                      ),
                    TextButton(
                      style: TextButton.styleFrom(
                        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                        minimumSize: Size.zero,
                        tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                      ),
                      onPressed: () => setState(() => _expanded = !_expanded),
                      child: Text(
                        'Sources (${citations.length}) ${_expanded ? "▲" : "▼"}',
                        style: const TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600),
                      ),
                    ),
                  ],
                ),
              ],
            ),
            if (disclaimer.isNotEmpty) ...[
              const SizedBox(height: 6),
              Text(disclaimer, style: Theme.of(context).textTheme.bodySmall),
            ],
            if (flags.isNotEmpty) ...[
              const SizedBox(height: 6),
              Wrap(
                spacing: 6,
                runSpacing: 4,
                children: flags
                    .map((f) => Chip(
                          label: Text('Caution: ${f.replaceAll("_", " ")}', style: const TextStyle(fontSize: 10.5)),
                          visualDensity: VisualDensity.compact,
                          backgroundColor: GlyTheme.coral.withValues(alpha: 0.14),
                        ))
                    .toList(),
              ),
            ],
            if (_expanded) ...[
              const Divider(height: 16),
              ...citations.map((c) => Container(
                    margin: const EdgeInsets.only(bottom: 8),
                    padding: const EdgeInsets.all(10),
                    decoration: BoxDecoration(
                      color: Theme.of(context).scaffoldBackgroundColor,
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          '[${c['citation_id']}] ${c['source_title']}',
                          style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
                        ),
                        Text(
                          '${c['organization']} · ${c['source_date']}',
                          style: Theme.of(context).textTheme.bodySmall?.copyWith(fontSize: 10.5),
                        ),
                        const SizedBox(height: 4),
                        Text((c['snippet'] ?? '').toString(), style: const TextStyle(fontSize: 11.5)),
                      ],
                    ),
                  )),
            ],
          ],
        ),
      ),
    );
  }
}
