import 'package:flutter/foundation.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:timezone/data/latest_all.dart' as tz;
import 'package:timezone/timezone.dart' as tz;

class NotificationPrefs {
  final bool enabled;
  final bool mealAlerts;
  final bool sugarMedChecks;
  final bool nightHealthSummary;

  const NotificationPrefs({
    this.enabled = true,
    this.mealAlerts = true,
    this.sugarMedChecks = true,
    this.nightHealthSummary = true,
  });
}

class NotificationService {
  static final NotificationService instance = NotificationService._();
  NotificationService._();

  static const _kEnabled = 'gc_notif_enabled';
  static const _kMeals = 'gc_notif_meals';
  static const _kSugarMeds = 'gc_notif_sugar_meds';
  static const _kNightSummary = 'gc_notif_night_summary';

  final FlutterLocalNotificationsPlugin _plugin = FlutterLocalNotificationsPlugin();
  bool _initialized = false;

  void _configureLocalTimeZone() {
    tz.initializeTimeZones();
    final offsetMs = DateTime.now().timeZoneOffset.inMilliseconds;
    // Match the device's current UTC offset to a real IANA timezone (e.g. Asia/Karachi for UTC+5)
    for (final loc in tz.timeZoneDatabase.locations.values) {
      if (loc.currentTimeZone.offset == offsetMs) {
        tz.setLocalLocation(loc);
        return;
      }
    }
    tz.setLocalLocation(tz.UTC);
  }

  Future<void> init() async {
    if (_initialized || kIsWeb) return;
    try {
      _configureLocalTimeZone();
      const androidSettings = AndroidInitializationSettings('@mipmap/ic_launcher');
      const initSettings = InitializationSettings(android: androidSettings);
      await _plugin.initialize(initSettings);

      final androidImpl = _plugin.resolvePlatformSpecificImplementation<AndroidFlutterLocalNotificationsPlugin>();
      await androidImpl?.requestNotificationsPermission();
      await androidImpl?.requestExactAlarmsPermission();
      _initialized = true;
    } catch (e) {
      debugPrint('Notification init skipped on this platform: $e');
    }
  }

  Future<NotificationPrefs> loadPrefs() async {
    final p = await SharedPreferences.getInstance();
    return NotificationPrefs(
      enabled: p.getBool(_kEnabled) ?? true,
      mealAlerts: p.getBool(_kMeals) ?? true,
      sugarMedChecks: p.getBool(_kSugarMeds) ?? true,
      nightHealthSummary: p.getBool(_kNightSummary) ?? true,
    );
  }

  Future<void> saveAndApplyPrefs(NotificationPrefs prefs) async {
    final p = await SharedPreferences.getInstance();
    await p.setBool(_kEnabled, prefs.enabled);
    await p.setBool(_kMeals, prefs.mealAlerts);
    await p.setBool(_kSugarMeds, prefs.sugarMedChecks);
    await p.setBool(_kNightSummary, prefs.nightHealthSummary);
    if (!prefs.enabled) {
      await cancelAll();
    } else {
      await scheduleDailyCareReminders(prefsOverride: prefs);
    }
  }

  Future<void> showInstantAlert({
    required int id,
    required String title,
    required String body,
    bool urgent = false,
  }) async {
    if (!_initialized || kIsWeb) return;
    final details = NotificationDetails(
      android: AndroidNotificationDetails(
        urgent ? 'glycadence_urgent' : 'glycadence_reminders',
        urgent ? 'Urgent Glucose Safety Alerts' : 'Daily Care Reminders',
        channelDescription: urgent
            ? 'Immediate alerts for low (<70 mg/dL) or high (>=250 mg/dL) readings'
            : 'Morning, lunch, night sugar, medicine & health summary reminders',
        importance: urgent ? Importance.max : Importance.high,
        priority: urgent ? Priority.max : Priority.high,
      ),
    );
    await _plugin.show(id, title, body, details);
  }

  Future<void> scheduleDailyCareReminders({NotificationPrefs? prefsOverride}) async {
    if (!_initialized || kIsWeb) return;
    final prefs = prefsOverride ?? await loadPrefs();
    await _plugin.cancelAll();
    if (!prefs.enabled) return;

    if (prefs.sugarMedChecks) {
      await _scheduleDaily(101, 8, 0, 'Morning Sugar & Meds', 'Log your fasting sugar and confirm your morning medicine.');
      await _scheduleDaily(102, 13, 30, 'Mid-Day Sugar Check', 'Check your mid-day glucose and log how you feel.');
      await _scheduleDaily(104, 20, 30, 'Evening Medicine Check', 'Have you taken your evening diabetes medicine?');
    }
    if (prefs.mealAlerts) {
      await _scheduleDaily(201, 8, 15, 'Breakfast Time', 'See your personalized breakfast options in Meals.');
      await _scheduleDaily(202, 13, 0, 'Lunch Guidance Ready', 'Check your personalized lunch plan based on today\'s sugar.');
      await _scheduleDaily(203, 19, 45, 'Dinner Reminder', 'Eating by 8:30 PM helps keep overnight sugar steady.');
    }
    if (prefs.nightHealthSummary) {
      await _scheduleDaily(301, 22, 0, 'Tonight\'s Health Summary', 'Log your night sugar and review your daily health recap.');
    }
  }

  Future<void> _scheduleDaily(int id, int hour, int minute, String title, String body) async {
    final now = tz.TZDateTime.now(tz.local);
    var scheduled = tz.TZDateTime(tz.local, now.year, now.month, now.day, hour, minute);
    if (!scheduled.isAfter(now)) {
      scheduled = scheduled.add(const Duration(days: 1));
    }

    const details = NotificationDetails(
      android: AndroidNotificationDetails(
        'glycadence_reminders',
        'Daily Care Reminders',
        channelDescription: 'Morning, lunch, night sugar, medicine & health summary reminders',
        importance: Importance.high,
        priority: Priority.high,
      ),
    );
    try {
      await _plugin.zonedSchedule(
        id,
        title,
        body,
        scheduled,
        details,
        androidScheduleMode: AndroidScheduleMode.exactAllowWhileIdle,
        uiLocalNotificationDateInterpretation: UILocalNotificationDateInterpretation.absoluteTime,
        matchDateTimeComponents: DateTimeComponents.time,
      );
    } catch (_) {
      try {
        await _plugin.zonedSchedule(
          id,
          title,
          body,
          scheduled,
          details,
          androidScheduleMode: AndroidScheduleMode.inexactAllowWhileIdle,
          uiLocalNotificationDateInterpretation: UILocalNotificationDateInterpretation.absoluteTime,
          matchDateTimeComponents: DateTimeComponents.time,
        );
      } catch (e) {
        debugPrint('Schedule reminder skipped: $e');
      }
    }
  }

  Future<void> cancelAll() async {
    if (!_initialized || kIsWeb) return;
    await _plugin.cancelAll();
  }
}
