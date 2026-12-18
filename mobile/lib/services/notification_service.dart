import 'package:flutter/foundation.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:timezone/data/latest_all.dart' as tz;
import 'package:timezone/timezone.dart' as tz;

class NotificationService {
  static final NotificationService instance = NotificationService._();
  NotificationService._();

  final FlutterLocalNotificationsPlugin _plugin = FlutterLocalNotificationsPlugin();
  bool _initialized = false;

  Future<void> init() async {
    if (_initialized || kIsWeb) return;
    try {
      tz.initializeTimeZones();
      const androidSettings = AndroidInitializationSettings('@mipmap/ic_launcher');
      const initSettings = InitializationSettings(android: androidSettings);
      await _plugin.initialize(initSettings);

      final androidImpl = _plugin.resolvePlatformSpecificImplementation<AndroidFlutterLocalNotificationsPlugin>();
      await androidImpl?.requestNotificationsPermission();
      _initialized = true;
    } catch (e) {
      debugPrint('Notification init skipped on this platform: $e');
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
            : 'Morning, mid-day, night glucose & medicine reminders',
        importance: urgent ? Importance.max : Importance.high,
        priority: urgent ? Priority.max : Priority.high,
      ),
    );
    await _plugin.show(id, title, body, details);
  }

  Future<void> scheduleDailyCareReminders() async {
    if (!_initialized || kIsWeb) return;
    await _scheduleDaily(101, 8, 0, 'Morning Sugar Check-In', 'Log your fasting morning glucose & medicines in GlyCadence.');
    await _scheduleDaily(102, 13, 30, 'Mid-Day Sugar & Meal Pulse', 'Log your mid-day reading and see personalized lunch guidance.');
    await _scheduleDaily(103, 21, 30, 'Night Check-In & Mood', 'Log your bedtime sugar and how you felt today for Cadie.');
    await _scheduleDaily(104, 20, 30, 'Evening Medicine Reminder', 'Check Dose Diary to mark your evening diabetes medicines.');
  }

  Future<void> _scheduleDaily(int id, int hour, int minute, String title, String body) async {
    final now = tz.TZDateTime.now(tz.local);
    var scheduled = tz.TZDateTime(tz.local, now.year, now.month, now.day, hour, minute);
    if (scheduled.isBefore(now)) {
      scheduled = scheduled.add(const Duration(days: 1));
    }
    const details = NotificationDetails(
      android: AndroidNotificationDetails(
        'glycadence_reminders',
        'Daily Care Reminders',
        channelDescription: 'Morning, mid-day, night glucose & medicine reminders',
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
        androidScheduleMode: AndroidScheduleMode.inexactAllowWhileIdle,
        uiLocalNotificationDateInterpretation: UILocalNotificationDateInterpretation.absoluteTime,
        matchDateTimeComponents: DateTimeComponents.time,
      );
    } catch (e) {
      debugPrint('Schedule reminder skipped: $e');
    }
  }

  Future<void> cancelAll() async {
    if (!_initialized || kIsWeb) return;
    await _plugin.cancelAll();
  }
}
