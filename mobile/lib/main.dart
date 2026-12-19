import 'package:flutter/material.dart';
import 'screens/ask_cadie_screen.dart';
import 'screens/auth_screen.dart';
import 'screens/care_hub_screen.dart';
import 'screens/exercise_screen.dart';
import 'screens/meals_screen.dart';
import 'screens/today_screen.dart';
import 'services/api_client.dart';
import 'services/notification_service.dart';
import 'services/voice_service.dart';
import 'theme.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await NotificationService.instance.init();
  runApp(const GlyCadenceApp());
}

class GlyCadenceApp extends StatefulWidget {
  const GlyCadenceApp({super.key});

  @override
  State<GlyCadenceApp> createState() => _GlyCadenceAppState();
}

class _GlyCadenceAppState extends State<GlyCadenceApp> {
  final GlyApiClient _api = GlyApiClient();
  final VoiceService _voice = VoiceService();

  bool _booting = true;
  bool _dark = false;
  int _tabIndex = 0;
  int _dataVersion = 0;
  final Set<int> _visitedTabs = {0};
  String? _pendingCadiePrompt;
  String _patientName = 'Patient';
  List<Map<String, dynamic>> _patients = [];

  @override
  void initState() {
    super.initState();
    _bootstrap();
  }

  Future<void> _bootstrap() async {
    await _api.init();
    await _voice.init();
    if (_api.token != null) {
      await _loadActivePatient();
    }
    await Future.delayed(const Duration(milliseconds: 1400));
    if (mounted) setState(() => _booting = false);
  }

  Future<void> _loadActivePatient() async {
    try {
      final pts = await _api.listPatients();
      if (pts.isNotEmpty) {
        final match = pts.firstWhere(
          (p) => p['id'].toString() == _api.activePatientId,
          orElse: () => pts.first,
        );
        await _api.setActivePatientId(match['id'].toString());
        if (mounted) {
          setState(() {
            _patients = pts;
            _patientName = (match['display_name'] ?? 'Patient').toString();
          });
        }
        await NotificationService.instance.scheduleDailyCareReminders();
      }
    } catch (_) {
      await _api.logout();
    }
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'GlyCadence',
      debugShowCheckedModeBanner: false,
      theme: GlyTheme.light(),
      darkTheme: GlyTheme.dark(),
      themeMode: _dark ? ThemeMode.dark : ThemeMode.light,
      home: _booting
          ? Scaffold(
              body: Center(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Image.asset('assets/images/glycadence-logo.png', height: 108),
                    const SizedBox(height: 16),
                    RichText(
                      text: TextSpan(
                        style: TextStyle(
                          fontSize: 28,
                          fontWeight: FontWeight.w800,
                          color: _dark ? GlyTheme.darkInk : GlyTheme.lightInk,
                        ),
                        children: const [
                          TextSpan(text: 'Gly'),
                          TextSpan(text: 'Cadence', style: TextStyle(color: GlyTheme.coral)),
                        ],
                      ),
                    ),
                    const SizedBox(height: 6),
                    Text(
                      'Your daily diabetes companion',
                      style: TextStyle(fontSize: 13, color: _dark ? GlyTheme.darkMuted : GlyTheme.lightMuted),
                    ),
                  ],
                ),
              ),
            )
          : (_api.token == null || _api.activePatientId == null)
              ? AuthScreen(
                  api: _api,
                  onAuthenticated: () async {
                    await _loadActivePatient();
                    if (mounted) setState(() => _tabIndex = 0);
                  },
                )
              : Scaffold(
                  appBar: AppBar(
                    title: Row(
                      children: [
                        Image.asset('assets/images/glycadence-logo.png', height: 28),
                        const SizedBox(width: 8),
                        RichText(
                          text: TextSpan(
                            style: TextStyle(
                              fontSize: 19,
                              fontWeight: FontWeight.w800,
                              color: _dark ? GlyTheme.darkInk : GlyTheme.lightInk,
                            ),
                            children: const [
                              TextSpan(text: 'Gly'),
                              TextSpan(text: 'Cadence', style: TextStyle(color: GlyTheme.coral)),
                            ],
                          ),
                        ),
                      ],
                    ),
                    actions: [
                      if (_patients.length > 1)
                        PopupMenuButton<String>(
                          tooltip: 'Switch Patient Profile',
                          icon: const Icon(Icons.switch_account_outlined),
                          onSelected: (pid) async {
                            final chosen = _patients.firstWhere((p) => p['id'].toString() == pid, orElse: () => _patients.first);
                            await _api.setActivePatientId(pid);
                            if (mounted) {
                              setState(() {
                                _patientName = (chosen['display_name'] ?? 'Patient').toString();
                                _visitedTabs
                                  ..clear()
                                  ..add(_tabIndex);
                              });
                            }
                          },
                          itemBuilder: (_) => _patients
                              .map((p) => PopupMenuItem<String>(
                                    value: p['id'].toString(),
                                    child: Text(
                                      (p['display_name'] ?? 'Patient').toString(),
                                      style: TextStyle(
                                        fontWeight: p['id'].toString() == _api.activePatientId ? FontWeight.w800 : FontWeight.normal,
                                      ),
                                    ),
                                  ))
                              .toList(),
                        ),
                      IconButton(
                        icon: Icon(_dark ? Icons.light_mode : Icons.dark_mode),
                        onPressed: () => setState(() => _dark = !_dark),
                      ),
                    ],
                  ),
                  body: IndexedStack(
                    key: ValueKey(_api.activePatientId),
                    index: _tabIndex,
                    children: [
                      TodayScreen(
                        api: _api,
                        voice: _voice,
                        patientId: _api.activePatientId!,
                        patientName: _patientName,
                        onNavigateTab: (idx) => setState(() {
                          _visitedTabs.add(idx);
                          _tabIndex = idx;
                        }),
                        onAskCadie: (prompt) => setState(() {
                          _pendingCadiePrompt = prompt;
                          _visitedTabs.add(1);
                          _tabIndex = 1;
                        }),
                        onDataLogged: () => setState(() => _dataVersion++),
                      ),
                      _visitedTabs.contains(1)
                          ? AskCadieScreen(
                              api: _api,
                              voice: _voice,
                              patientId: _api.activePatientId!,
                              pendingPrompt: _pendingCadiePrompt,
                              onPromptConsumed: () => setState(() => _pendingCadiePrompt = null),
                            )
                          : const SizedBox.shrink(),
                      _visitedTabs.contains(2)
                          ? MealsScreen(
                              api: _api,
                              voice: _voice,
                              patientId: _api.activePatientId!,
                              dataVersion: _dataVersion,
                            )
                          : const SizedBox.shrink(),
                      _visitedTabs.contains(3)
                          ? ExerciseScreen(api: _api, voice: _voice, patientId: _api.activePatientId!)
                          : const SizedBox.shrink(),
                      _visitedTabs.contains(4)
                          ? CareHubScreen(
                              api: _api,
                              voice: _voice,
                              patientId: _api.activePatientId!,
                              patientName: _patientName,
                              isDark: _dark,
                              onToggleTheme: () => setState(() => _dark = !_dark),
                              onLogout: () async {
                                await _api.logout();
                                if (mounted) setState(() {});
                              },
                              onProfileChanged: () => _loadActivePatient(),
                            )
                          : const SizedBox.shrink(),
                    ],
                  ),
                  bottomNavigationBar: SafeArea(
                    top: false,
                    child: Padding(
                      padding: const EdgeInsets.fromLTRB(16, 4, 16, 12),
                      child: Container(
                        height: 64,
                        padding: const EdgeInsets.symmetric(horizontal: 8),
                        decoration: BoxDecoration(
                          color: _dark ? const Color(0xFF1E222D) : GlyTheme.lightInk,
                          borderRadius: BorderRadius.circular(32),
                          boxShadow: [
                            BoxShadow(
                              color: Colors.black.withValues(alpha: 0.14),
                              blurRadius: 18,
                              offset: const Offset(0, 6),
                            ),
                          ],
                        ),
                        child: Row(
                          mainAxisAlignment: MainAxisAlignment.spaceAround,
                          children: [
                            _navItem(0, Icons.home_rounded, 'Today'),
                            _navItem(1, Icons.mic_rounded, 'Cadie'),
                            _navItem(2, Icons.restaurant_rounded, 'Meals'),
                            _navItem(3, Icons.fitness_center_rounded, 'Move'),
                            _navItem(4, Icons.grid_view_rounded, 'Care'),
                          ],
                        ),
                      ),
                    ),
                  ),
                ),
    );
  }

  Widget _navItem(int idx, IconData icon, String label) {
    final active = _tabIndex == idx;
    return GestureDetector(
      onTap: () => setState(() {
        _visitedTabs.add(idx);
        _tabIndex = idx;
      }),
      behavior: HitTestBehavior.opaque,
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 200),
        padding: EdgeInsets.symmetric(horizontal: active ? 14 : 10, vertical: 8),
        decoration: BoxDecoration(
          color: active ? GlyTheme.coral : Colors.transparent,
          borderRadius: BorderRadius.circular(24),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon, size: 20, color: active ? Colors.white : Colors.white70),
            if (active) ...[
              const SizedBox(width: 6),
              Text(label, style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700, fontSize: 12.5)),
            ],
          ],
        ),
      ),
    );
  }
}
