import 'dart:convert';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

class GlyApiClient {
  static const _tokenKey = 'gc_jwt_token';
  static const _baseUrlKey = 'gc_api_base_url';
  static const _patientIdKey = 'gc_active_patient_id';

  static const _defaultBaseUrl = 'https://glycadence-production.up.railway.app';

  final http.Client _client = http.Client();
  String baseUrl = _defaultBaseUrl;
  String? token;
  String? activePatientId;

  Future<void> init() async {
    final prefs = await SharedPreferences.getInstance();
    final saved = prefs.getString(_baseUrlKey);
    if (saved == null || saved.isEmpty || saved.contains('127.0.0.1') || saved.contains('10.1.160.126')) {
      baseUrl = _defaultBaseUrl;
      await prefs.setString(_baseUrlKey, baseUrl);
    } else {
      baseUrl = saved;
    }
    token = prefs.getString(_tokenKey);
    activePatientId = prefs.getString(_patientIdKey);
  }

  Future<void> setBaseUrl(String url) async {
    final cleaned = url.trim().replaceAll(RegExp(r'/+$'), '');
    if (cleaned.isEmpty) return;
    baseUrl = cleaned;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_baseUrlKey, baseUrl);
  }

  Future<void> setToken(String? newToken) async {
    token = newToken;
    final prefs = await SharedPreferences.getInstance();
    if (newToken == null) {
      await prefs.remove(_tokenKey);
    } else {
      await prefs.setString(_tokenKey, newToken);
    }
  }

  Future<void> setActivePatientId(String? pid) async {
    activePatientId = pid;
    final prefs = await SharedPreferences.getInstance();
    if (pid == null) {
      await prefs.remove(_patientIdKey);
    } else {
      await prefs.setString(_patientIdKey, pid);
    }
  }

  Map<String, String> _headers() => {
        'Content-Type': 'application/json',
        if (token != null && token!.isNotEmpty) 'Authorization': 'Bearer $token',
      };

  Future<dynamic> _request(String method, String path, {Map<String, dynamic>? body}) async {
    final uri = Uri.parse('$baseUrl$path');
    http.Response res;
    if (method == 'GET') {
      res = await _client.get(uri, headers: _headers()).timeout(const Duration(seconds: 30));
    } else if (method == 'POST') {
      res = await _client
          .post(uri, headers: _headers(), body: jsonEncode(body ?? {}))
          .timeout(const Duration(seconds: 45));
    } else if (method == 'PUT') {
      res = await _client
          .put(uri, headers: _headers(), body: jsonEncode(body ?? {}))
          .timeout(const Duration(seconds: 30));
    } else if (method == 'PATCH') {
      res = await _client
          .patch(uri, headers: _headers(), body: jsonEncode(body ?? {}))
          .timeout(const Duration(seconds: 30));
    } else if (method == 'DELETE') {
      res = await _client.delete(uri, headers: _headers()).timeout(const Duration(seconds: 30));
    } else {
      throw Exception('Unsupported method $method');
    }

    if (res.statusCode == 204) return null;
    final decoded = res.body.isNotEmpty ? jsonDecode(res.body) : {};
    if (res.statusCode >= 400) {
      final detail = decoded is Map ? (decoded['detail'] ?? decoded['error'] ?? res.body) : res.body;
      throw Exception('HTTP ${res.statusCode}: $detail');
    }
    return decoded;
  }

  // Auth
  Future<void> register(String email, String password) async {
    await _request('POST', '/api/v1/auth/register', body: {'email': email, 'password': password});
  }

  Future<String> login(String email, String password) async {
    final data = await _request('POST', '/api/v1/auth/login', body: {'email': email, 'password': password})
        as Map<String, dynamic>;
    final tok = data['access_token'] as String;
    await setToken(tok);
    return tok;
  }

  Future<void> logout() async {
    await setToken(null);
    await setActivePatientId(null);
  }

  // Patients
  Future<List<Map<String, dynamic>>> listPatients() async {
    final list = await _request('GET', '/api/v1/patients') as List<dynamic>;
    return list.cast<Map<String, dynamic>>();
  }

  Future<Map<String, dynamic>> updatePatientName(String pid, String displayName) async {
    return await _request('PATCH', '/api/v1/patients/$pid', body: {'display_name': displayName})
        as Map<String, dynamic>;
  }

  // Today, Glucose & Daily Pulse
  Future<Map<String, dynamic>> getTodayOverview(String pid) async {
    return await _request('GET', '/api/v1/patients/$pid/overview') as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> getGlucoseReadings(String pid, {int days = 1}) async {
    return await _request('GET', '/api/v1/patients/$pid/glucose/readings?days=$days') as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> submitDailyPulse(
    String pid, {
    required String slot,
    required double glucoseMgDl,
    required String medsTakenStatus,
    String? feelingNote,
  }) async {
    return await _request('POST', '/api/v1/patients/$pid/daily-pulse', body: {
      'slot': slot,
      'glucose_mg_dl': glucoseMgDl,
      'meds_taken_status': medsTakenStatus,
      if (feelingNote != null && feelingNote.trim().isNotEmpty) 'feeling_note': feelingNote.trim(),
    }) as Map<String, dynamic>;
  }

  // Ask Cadie Chat + RAG + Voice Walkthrough
  Future<List<Map<String, dynamic>>> listChatSessions(String pid) async {
    final list = await _request('GET', '/api/v1/patients/$pid/chat/sessions') as List<dynamic>;
    return list.cast<Map<String, dynamic>>();
  }

  Future<Map<String, dynamic>> createChatSession(String pid, {String? title}) async {
    return await _request('POST', '/api/v1/patients/$pid/chat/sessions', body: {
      if (title != null) 'title': title,
    }) as Map<String, dynamic>;
  }

  Future<List<Map<String, dynamic>>> getChatMessages(String pid, String sid) async {
    final list = await _request('GET', '/api/v1/patients/$pid/chat/sessions/$sid/messages') as List<dynamic>;
    return list.cast<Map<String, dynamic>>();
  }

  Future<Map<String, dynamic>> sendChatMessage(String pid, String sid, String content) async {
    return await _request('POST', '/api/v1/patients/$pid/chat/sessions/$sid/messages', body: {
      'content': content,
      'mode': 'auto',
    }) as Map<String, dynamic>;
  }

  Future<void> deleteChatSession(String pid, String sid) async {
    await _request('DELETE', '/api/v1/patients/$pid/chat/sessions/$sid');
  }

  Future<void> clearChatSession(String pid, String sid) async {
    await _request('DELETE', '/api/v1/patients/$pid/chat/sessions/$sid/messages');
  }

  Future<Map<String, dynamic>> getVoiceWalkthrough(String pid, String domain, String topic, {String? lastAnswer}) async {
    return await _request('POST', '/api/v1/patients/$pid/voice/walkthrough', body: {
      'domain': domain,
      'topic': topic,
      if (lastAnswer != null) 'last_answer': lastAnswer,
    }) as Map<String, dynamic>;
  }

  // Meals & Kitchen Chef
  Future<Map<String, dynamic>> getMealPlan(String pid) async {
    return await _request('GET', '/api/v1/patients/$pid/meals/plan') as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> logMeal(
    String pid, {
    required String description,
    required String mealType,
    double? carbsG,
    double? glucoseMgDl,
  }) async {
    return await _request('POST', '/api/v1/patients/$pid/meals/log', body: {
      'description': description,
      'meal_type': mealType,
      if (carbsG != null) 'carbs_g': carbsG,
      if (glucoseMgDl != null) 'glucose_mg_dl': glucoseMgDl,
    }) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> makeRecipeFromIngredients(String pid, String ingredientsText, String mealType) async {
    return await _request('POST', '/api/v1/patients/$pid/meals/from-ingredients', body: {
      'ingredients_text': ingredientsText,
      'meal_type': mealType,
    }) as Map<String, dynamic>;
  }

  // Medicines
  Future<Map<String, dynamic>> getMedicinesSummary(String pid) async {
    return await _request('GET', '/api/v1/patients/$pid/medicines/summary') as Map<String, dynamic>;
  }

  Future<void> logMedicine(String pid, String medId, String status) async {
    await _request('POST', '/api/v1/patients/$pid/medicines/log', body: {
      'medication_id': medId,
      'status': status,
    });
  }

  Future<void> addMedicine(
    String pid, {
    required String name,
    required String drugClass,
    required String dose,
    required String schedule,
    required double unitsOnHand,
  }) async {
    await _request('POST', '/api/v1/patients/$pid/medicines/add', body: {
      'medication_name': name,
      'drug_class': drugClass,
      'recorded_dose': dose,
      'prescribed_schedule': schedule,
      'units_on_hand': unitsOnHand,
    });
  }

  // Exercise
  Future<Map<String, dynamic>> getExercisePlan(String pid) async {
    return await _request('GET', '/api/v1/patients/$pid/exercise/plan') as Map<String, dynamic>;
  }

  Future<void> logExercise(String pid, String activityType, int durationMin, String intensity) async {
    await _request('POST', '/api/v1/patients/$pid/exercise/log', body: {
      'activity_type': activityType,
      'duration_min': durationMin,
      'intensity': intensity,
    });
  }

  // Wellbeing, Ramadan & Doctor Visit Report
  Future<Map<String, dynamic>> getWellbeingSummary(String pid) async {
    return await _request('GET', '/api/v1/patients/$pid/wellbeing/summary') as Map<String, dynamic>;
  }

  Future<List<Map<String, dynamic>>> getWellbeingChatHistory(String pid) async {
    final list = await _request('GET', '/api/v1/patients/$pid/wellbeing/chat/history') as List<dynamic>;
    return list.cast<Map<String, dynamic>>();
  }

  Future<void> clearWellbeingChatHistory(String pid) async {
    await _request('DELETE', '/api/v1/patients/$pid/wellbeing/chat/history');
  }

  Future<Map<String, dynamic>> talkToKindred(String pid, String message) async {
    return await _request('POST', '/api/v1/patients/$pid/wellbeing/chat', body: {
      'message': message,
      'mode': 'auto',
    }) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> getRamadanPlan(String pid) async {
    return await _request('GET', '/api/v1/patients/$pid/fasting/plan') as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> getVisitReport(String pid) async {
    return await _request('GET', '/api/v1/patients/$pid/visit-report') as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> getPreferences(String pid) async {
    return await _request('GET', '/api/v1/patients/$pid/preferences') as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> updatePreferences(String pid, Map<String, dynamic> body) async {
    return await _request('PUT', '/api/v1/patients/$pid/preferences', body: body) as Map<String, dynamic>;
  }
}
