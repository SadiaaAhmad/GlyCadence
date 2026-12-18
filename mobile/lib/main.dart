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
  bool _dark = true;
  int _tabIndex = 0;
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
                              setState(() => _patientName = (chosen['display_name'] ?? 'Patient').toString());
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
                        patientId: _api.activePatientId!,
                        patientName: _patientName,
                        onNavigateTab: (idx) => setState(() => _tabIndex = idx),
                      ),
                      AskCadieScreen(api: _api, voice: _voice, patientId: _api.activePatientId!),
                      MealsScreen(api: _api, voice: _voice, patientId: _api.activePatientId!),
                      ExerciseScreen(api: _api, voice: _voice, patientId: _api.activePatientId!),
                      CareHubScreen(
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
                      ),
                    ],
                  ),
                  bottomNavigationBar: NavigationBar(
                    selectedIndex: _tabIndex,
                    onDestinationSelected: (i) => setState(() => _tabIndex = i),
                    indicatorColor: GlyTheme.coral.withValues(alpha: 0.18),
                    destinations: const [
                      NavigationDestination(icon: Icon(Icons.home_outlined), selectedIcon: Icon(Icons.home, color: GlyTheme.coral), label: 'Today'),
                      NavigationDestination(icon: Icon(Icons.mic_none), selectedIcon: Icon(Icons.mic, color: GlyTheme.coral), label: 'Ask Cadie'),
                      NavigationDestination(icon: Icon(Icons.restaurant_outlined), selectedIcon: Icon(Icons.restaurant, color: GlyTheme.coral), label: 'Meals'),
                      NavigationDestination(icon: Icon(Icons.fitness_center_outlined), selectedIcon: Icon(Icons.fitness_center, color: GlyTheme.coral), label: 'Exercise'),
                      NavigationDestination(icon: Icon(Icons.grid_view_outlined), selectedIcon: Icon(Icons.grid_view, color: GlyTheme.coral), label: 'Care'),
                    ],
                  ),
                ),
    );
  }
}
