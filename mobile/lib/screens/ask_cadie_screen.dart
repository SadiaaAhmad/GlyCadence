import 'package:flutter/material.dart';
import '../services/api_client.dart';
import '../services/voice_service.dart';
import '../theme.dart';

class AskCadieScreen extends StatefulWidget {
  final GlyApiClient api;
  final VoiceService voice;
  final String patientId;
  final String? pendingPrompt;
  final VoidCallback? onPromptConsumed;

  const AskCadieScreen({
    super.key,
    required this.api,
    required this.voice,
    required this.patientId,
    this.pendingPrompt,
    this.onPromptConsumed,
  });

  @override
  State<AskCadieScreen> createState() => _AskCadieScreenState();
}

class _AskCadieScreenState extends State<AskCadieScreen> with AutomaticKeepAliveClientMixin {
  final _inputCtrl = TextEditingController();
  final _scrollCtrl = ScrollController();

  List<Map<String, dynamic>> _sessions = [];
  String? _sessionId;
  List<Map<String, dynamic>> _messages = [];
  bool _loadingHistory = false;
  bool _sending = false;
  bool _listening = false;
  bool _voiceAutoSpeak = false;
  int? _speakingIdx;
  String _partialSpeech = '';

  @override
  bool get wantKeepAlive => true;

  @override
  void initState() {
    super.initState();
    _loadSession().then((_) => _consumePendingPrompt());
  }

  @override
  void didUpdateWidget(covariant AskCadieScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.patientId != oldWidget.patientId) {
      _sessionId = null;
      _messages = [];
      _sessions = [];
      _loadSession();
    }
    if (widget.pendingPrompt != null && widget.pendingPrompt != oldWidget.pendingPrompt) {
      _consumePendingPrompt();
    }
  }

  void _consumePendingPrompt() {
    final p = widget.pendingPrompt;
    if (p != null && p.trim().isNotEmpty) {
      widget.onPromptConsumed?.call();
      _send(p);
    }
  }

  @override
  void dispose() {
    _inputCtrl.dispose();
    _scrollCtrl.dispose();
    super.dispose();
  }

  Future<void> _loadSession({String? selectId}) async {
    if (mounted) setState(() => _loadingHistory = true);
    try {
      final sessions = await widget.api.listChatSessions(widget.patientId);
      if (!mounted) return;
      _sessions = sessions;
      if (sessions.isNotEmpty) {
        final target = selectId != null
            ? sessions.firstWhere((s) => s['id'].toString() == selectId, orElse: () => sessions.first)
            : sessions.firstWhere((s) => ((s['message_count'] as num?) ?? 0) > 0, orElse: () => sessions.first);
        _sessionId = target['id'].toString();
        final msgs = await widget.api.getChatMessages(widget.patientId, _sessionId!);
        if (mounted) setState(() => _messages = msgs);
        _scrollToBottom();
      } else {
        if (mounted) {
          setState(() {
            _sessionId = null;
            _messages = [];
          });
        }
      }
    } catch (_) {
    } finally {
      if (mounted) setState(() => _loadingHistory = false);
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

  Future<void> _confirmDeleteSession(String sid) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Delete Chat?'),
        content: const Text('This permanently deletes this conversation from your history.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: GlyTheme.coral),
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (ok == true) {
      await widget.api.deleteChatSession(widget.patientId, sid);
      if (_sessionId == sid) {
        _sessionId = null;
        _messages = [];
      }
      await _loadSession();
    }
  }

  void _openHistorySheet() {
    showModalBottomSheet(
      context: context,
      showDragHandle: true,
      builder: (ctx) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 4, 16, 10),
              child: Row(
                children: [
                  const Text('Saved Cadie Chats', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800)),
                  const Spacer(),
                  TextButton.icon(
                    onPressed: () {
                      Navigator.pop(ctx);
                      setState(() {
                        _sessionId = null;
                        _messages = [];
                      });
                    },
                    icon: const Icon(Icons.add, size: 16),
                    label: const Text('New Chat'),
                  ),
                ],
              ),
            ),
            if (_sessions.isEmpty)
              const Padding(
                padding: EdgeInsets.all(24),
                child: Text('No saved conversations yet.'),
              )
            else
              Flexible(
                child: ListView.separated(
                  shrinkWrap: true,
                  itemCount: _sessions.length,
                  separatorBuilder: (_, _) => const Divider(height: 1),
                  itemBuilder: (_, idx) {
                    final s = _sessions[idx];
                    final sid = s['id'].toString();
                    final isCurrent = sid == _sessionId;
                    return ListTile(
                      leading: Icon(Icons.chat_bubble_outline, color: isCurrent ? GlyTheme.coral : null, size: 20),
                      title: Text(
                        (s['title'] ?? 'Conversation with Cadie').toString(),
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(fontWeight: isCurrent ? FontWeight.w800 : FontWeight.w600, fontSize: 14),
                      ),
                      subtitle: Text(
                        (s['last_message_preview'] ?? '${s['message_count'] ?? 0} messages').toString(),
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(fontSize: 12),
                      ),
                      trailing: IconButton(
                        icon: const Icon(Icons.delete_outline, size: 20, color: GlyTheme.coral),
                        tooltip: 'Delete chat',
                        onPressed: () async {
                          Navigator.pop(ctx);
                          await _confirmDeleteSession(sid);
                        },
                      ),
                      onTap: () {
                        Navigator.pop(ctx);
                        _loadSession(selectId: sid);
                      },
                    );
                  },
                ),
              ),
          ],
        ),
      ),
    );
  }

  Future<void> _send(String rawText) async {
    final text = rawText.trim();
    if (text.isEmpty || _sending) return;
    _inputCtrl.clear();
    setState(() => _sending = true);
    try {
      if (_sessionId == null) {
        final created = await widget.api.createChatSession(widget.patientId, title: text.length > 40 ? text.substring(0, 40) : text);
        _sessionId = created['id'].toString();
      }
      final turn = await widget.api.sendChatMessage(widget.patientId, _sessionId!, text);
      final pMsg = turn['patient_message'] as Map<String, dynamic>;
      final cMsg = Map<String, dynamic>.from(turn['cadie_message'] as Map<String, dynamic>);
      cMsg['helpers_used'] = turn['helpers_used'] ?? [];
      setState(() {
        _messages = [..._messages, pMsg, cMsg];
      });
      widget.api.listChatSessions(widget.patientId).then((s) {
        if (mounted) setState(() => _sessions = s);
      }).catchError((_) {});
      if (_voiceAutoSpeak) {
        await widget.voice.speak((cMsg['content'] ?? '').toString());
      }
      _scrollToBottom();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Cadie error: $e')));
      }
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Future<void> _toggleMic() async {
    if (_listening) {
      await widget.voice.stopListening();
      setState(() => _listening = false);
      return;
    }
    setState(() {
      _listening = true;
      _partialSpeech = '';
      _voiceAutoSpeak = true;
    });
    await widget.voice.startListening(
      onPartial: (p) {
        if (mounted) setState(() => _partialSpeech = p);
      },
      onFinal: (finalText) {
        if (mounted) {
          setState(() {
            _listening = false;
            _partialSpeech = '';
          });
          _send(finalText);
        }
      },
    );
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 10, 6),
          child: Row(
            children: [
              const Text('Ask Cadie', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
              const Spacer(),
              IconButton(
                onPressed: _openHistorySheet,
                tooltip: 'Chat History',
                icon: const Icon(Icons.history, size: 20),
                visualDensity: VisualDensity.compact,
              ),
              if (_sessionId != null && _messages.isNotEmpty)
                IconButton(
                  onPressed: _sending ? null : () => _confirmDeleteSession(_sessionId!),
                  tooltip: 'Delete this chat',
                  icon: const Icon(Icons.delete_outline, size: 20, color: GlyTheme.coral),
                  visualDensity: VisualDensity.compact,
                ),
              IconButton(
                onPressed: _sending
                    ? null
                    : () => setState(() {
                          _sessionId = null;
                          _messages = [];
                        }),
                tooltip: 'New Chat',
                icon: const Icon(Icons.add_comment_outlined, size: 20),
                visualDensity: VisualDensity.compact,
              ),
              const SizedBox(width: 2),
              FilterChip(
                selected: _voiceAutoSpeak,
                label: Text(_voiceAutoSpeak ? 'Voice On' : 'Voice Off', style: const TextStyle(fontSize: 11.5)),
                avatar: Icon(_voiceAutoSpeak ? Icons.volume_up : Icons.volume_off, size: 15),
                onSelected: (v) async {
                  if (!v) await widget.voice.stopSpeaking();
                  setState(() => _voiceAutoSpeak = v);
                },
              ),
            ],
          ),
        ),
        if (_loadingHistory) const LinearProgressIndicator(color: GlyTheme.coral),
        Expanded(
          child: _messages.isEmpty
              ? Center(
                  child: SingleChildScrollView(
                    padding: const EdgeInsets.all(20),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Image.asset('assets/images/glycadence-logo.png', height: 56),
                        const SizedBox(height: 10),
                        const Text('Tap the mic or type a question', style: TextStyle(fontWeight: FontWeight.w700)),
                        const SizedBox(height: 8),
                        Wrap(
                          spacing: 8,
                          runSpacing: 8,
                          alignment: WrapAlignment.center,
                          children: [
                            'Which meals keep my sugar steady?',
                            'Explain my medicines',
                            'Plan my Ramadan suhoor & iftar',
                          ]
                              .map((q) => ActionChip(label: Text(q, style: const TextStyle(fontSize: 12)), onPressed: () => _send(q)))
                              .toList(),
                        ),
                      ],
                    ),
                  ),
                )
              : ListView.builder(
                  controller: _scrollCtrl,
                  padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
                  itemCount: _messages.length,
                  itemBuilder: (context, idx) {
                    final m = _messages[idx];
                    final isPatient = m['role'] == 'patient';
                    final helpers = (m['helpers_used'] as List<dynamic>? ?? [])
                        .map((h) => h is Map ? (h['helper_name'] ?? h['agent'] ?? '').toString() : h.toString())
                        .where((s) => s.isNotEmpty)
                        .toList();
                    return Align(
                      alignment: isPatient ? Alignment.centerRight : Alignment.centerLeft,
                      child: Container(
                        margin: const EdgeInsets.only(bottom: 12),
                        constraints: BoxConstraints(maxWidth: MediaQuery.of(context).size.width * 0.88),
                        child: Column(
                          crossAxisAlignment: isPatient ? CrossAxisAlignment.end : CrossAxisAlignment.start,
                          children: [
                            Container(
                              padding: const EdgeInsets.all(13),
                              decoration: BoxDecoration(
                                color: isPatient ? GlyTheme.coral : Theme.of(context).cardTheme.color,
                                borderRadius: BorderRadius.circular(16),
                                border: isPatient ? null : Border.all(color: Theme.of(context).dividerColor),
                              ),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  if (!isPatient && helpers.isNotEmpty) ...[
                                    Text(
                                      'Consulted: ${helpers.join(" · ")}',
                                      style: const TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: GlyTheme.coral),
                                    ),
                                    const SizedBox(height: 4),
                                  ],
                                  Text(
                                    (m['content'] ?? '').toString(),
                                    style: TextStyle(color: isPatient ? Colors.white : null, fontSize: 14, height: 1.4),
                                  ),
                                  if (!isPatient) ...[
                                    const SizedBox(height: 6),
                                    Align(
                                      alignment: Alignment.centerRight,
                                      child: TextButton.icon(
                                        style: TextButton.styleFrom(
                                          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                                          minimumSize: Size.zero,
                                        ),
                                        onPressed: () async {
                                          if (_speakingIdx == idx) {
                                            await widget.voice.stopSpeaking();
                                            if (mounted) setState(() => _speakingIdx = null);
                                          } else {
                                            setState(() => _speakingIdx = idx);
                                            await widget.voice.speak((m['content'] ?? '').toString());
                                          }
                                        },
                                        icon: Icon(
                                          _speakingIdx == idx ? Icons.stop_circle_outlined : Icons.volume_up,
                                          size: 15,
                                          color: GlyTheme.coral,
                                        ),
                                        label: Text(
                                          _speakingIdx == idx ? 'Stop' : 'Listen',
                                          style: const TextStyle(fontSize: 11.5),
                                        ),
                                      ),
                                    ),
                                  ],
                                ],
                              ),
                            ),
                          ],
                        ),
                      ),
                    );
                  },
                ),
        ),
        if (_listening)
          Container(
            width: double.infinity,
            margin: const EdgeInsets.symmetric(horizontal: 14, vertical: 4),
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(
              color: GlyTheme.coral.withValues(alpha: 0.14),
              borderRadius: BorderRadius.circular(12),
            ),
            child: Text('Listening… ${_partialSpeech.isEmpty ? "Speak now" : _partialSpeech}',
                style: const TextStyle(color: GlyTheme.coral, fontWeight: FontWeight.w600, fontSize: 12.5)),
          ),
        if (_sending) const LinearProgressIndicator(color: GlyTheme.coral),
        SafeArea(
          top: false,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(12, 6, 12, 10),
            child: Row(
              children: [
                IconButton.filledTonal(
                  onPressed: _sending ? null : _toggleMic,
                  style: IconButton.styleFrom(
                    backgroundColor: _listening ? GlyTheme.coral : null,
                    foregroundColor: _listening ? Colors.white : null,
                  ),
                  icon: Icon(_listening ? Icons.mic_off : Icons.mic),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: TextField(
                    controller: _inputCtrl,
                    onSubmitted: _send,
                    decoration: const InputDecoration(
                      hintText: 'Ask Cadie or tap mic...',
                      border: OutlineInputBorder(),
                      isDense: true,
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                IconButton.filled(
                  style: IconButton.styleFrom(backgroundColor: GlyTheme.coral, foregroundColor: Colors.white),
                  onPressed: _sending ? null : () => _send(_inputCtrl.text),
                  icon: const Icon(Icons.send),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}
