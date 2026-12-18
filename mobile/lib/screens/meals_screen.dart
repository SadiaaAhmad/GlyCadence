import 'package:flutter/material.dart';
import '../services/api_client.dart';
import '../services/voice_service.dart';
import '../theme.dart';
import '../widgets/verification_card.dart';

class MealsScreen extends StatefulWidget {
  final GlyApiClient api;
  final VoiceService voice;
  final String patientId;

  const MealsScreen({super.key, required this.api, required this.voice, required this.patientId});

  @override
  State<MealsScreen> createState() => _MealsScreenState();
}

class _MealsScreenState extends State<MealsScreen> {
  Map<String, dynamic>? _plan;
  Map<String, dynamic>? _chefResult;
  bool _loadingPlan = true;
  bool _chefBusy = false;
  bool _logBusy = false;

  final _ingCtrl = TextEditingController();
  String _chefType = 'dinner';
  final _logDescCtrl = TextEditingController();
  final _logSugarCtrl = TextEditingController();
  String _logType = 'lunch';

  @override
  void initState() {
    super.initState();
    _loadPlan();
  }

  @override
  void dispose() {
    _ingCtrl.dispose();
    _logDescCtrl.dispose();
    _logSugarCtrl.dispose();
    super.dispose();
  }

  Future<void> _loadPlan() async {
    setState(() => _loadingPlan = true);
    try {
      final p = await widget.api.getMealPlan(widget.patientId);
      if (mounted) setState(() => _plan = p);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Could not load meal plan: $e')));
      }
    } finally {
      if (mounted) setState(() => _loadingPlan = false);
    }
  }

  Future<void> _runChef() async {
    if (_ingCtrl.text.trim().isEmpty) return;
    setState(() => _chefBusy = true);
    try {
      final r = await widget.api.makeRecipeFromIngredients(widget.patientId, _ingCtrl.text.trim(), _chefType);
      if (mounted) setState(() => _chefResult = r);
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Chef error: $e')));
    } finally {
      if (mounted) setState(() => _chefBusy = false);
    }
  }

  Future<void> _logMeal() async {
    if (_logDescCtrl.text.trim().isEmpty) return;
    setState(() => _logBusy = true);
    try {
      await widget.api.logMeal(
        widget.patientId,
        description: _logDescCtrl.text.trim(),
        mealType: _logType,
        glucoseMgDl: double.tryParse(_logSugarCtrl.text.trim()),
      );
      _logDescCtrl.clear();
      _logSugarCtrl.clear();
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Meal logged to your history.')));
      }
    } finally {
      if (mounted) setState(() => _logBusy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final slots = ((_plan?['slots'] as List<dynamic>?) ?? []).cast<Map<String, dynamic>>();
    return DefaultTabController(
      length: 3,
      child: Column(
        children: [
          const TabBar(
            labelColor: GlyTheme.coral,
            indicatorColor: GlyTheme.coral,
            tabs: [
              Tab(text: 'My Plan'),
              Tab(text: 'Kitchen Chef'),
              Tab(text: 'Log Meal'),
            ],
          ),
          Expanded(
            child: TabBarView(
              children: [
                // Tab 1: Personalized Meal Plan
                _loadingPlan
                    ? const Center(child: CircularProgressIndicator(color: GlyTheme.coral))
                    : ListView(
                        padding: const EdgeInsets.all(14),
                        children: [
                          VerificationCard(
                            verification: _plan?['verification'] as Map<String, dynamic>?,
                            voice: widget.voice,
                          ),
                          const SizedBox(height: 10),
                          ...slots.map((sl) {
                            final recs = (sl['recommended_recipes'] as List<dynamic>? ?? []).cast<Map<String, dynamic>>();
                            return Card(
                              margin: const EdgeInsets.only(bottom: 12),
                              child: Padding(
                                padding: const EdgeInsets.all(14),
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Row(
                                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                                      children: [
                                        Text((sl['slot'] ?? '').toString().toUpperCase(),
                                            style: const TextStyle(fontWeight: FontWeight.w800, color: GlyTheme.coral)),
                                        Text((sl['suggested_window'] ?? '').toString(),
                                            style: Theme.of(context).textTheme.bodySmall),
                                      ],
                                    ),
                                    const SizedBox(height: 4),
                                    Text((sl['reason_chip'] ?? '').toString(), style: const TextStyle(fontSize: 12.5)),
                                    const Divider(height: 16),
                                    ...recs.take(3).map((rec) {
                                      final nut = (rec['nutrition'] as Map<String, dynamic>?) ?? {};
                                      return ListTile(
                                        contentPadding: EdgeInsets.zero,
                                        title: Text((rec['name'] ?? '').toString(), style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13.5)),
                                        subtitle: Text(
                                            '${nut['carbs_g']}g carbs · ${nut['sugar_g']}g sugar · ${nut['fibre_g']}g fibre · ${nut['gl_band']} GL',
                                            style: const TextStyle(fontSize: 11.5)),
                                      );
                                    }),
                                  ],
                                ),
                              ),
                            );
                          }),
                        ],
                      ),

                // Tab 2: Strict Kitchen Chef
                ListView(
                  padding: const EdgeInsets.all(16),
                  children: [
                    const Text('Make a Sugar-Friendly Recipe From Your Kitchen',
                        style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
                    const SizedBox(height: 6),
                    Text('Strictly uses ONLY the ingredients you type.', style: Theme.of(context).textTheme.bodySmall),
                    const SizedBox(height: 12),
                    TextField(
                      controller: _ingCtrl,
                      decoration: const InputDecoration(
                        labelText: 'Ingredients (e.g. eggs, spinach, tomato, carrot)',
                        border: OutlineInputBorder(),
                      ),
                    ),
                    const SizedBox(height: 10),
                    DropdownButtonFormField<String>(
                      initialValue: _chefType,
                      decoration: const InputDecoration(labelText: 'Meal Type', border: OutlineInputBorder(), isDense: true),
                      items: const [
                        DropdownMenuItem(value: 'breakfast', child: Text('Breakfast')),
                        DropdownMenuItem(value: 'lunch', child: Text('Lunch')),
                        DropdownMenuItem(value: 'dinner', child: Text('Dinner')),
                        DropdownMenuItem(value: 'snack', child: Text('Snack')),
                      ],
                      onChanged: (v) => setState(() => _chefType = v ?? 'dinner'),
                    ),
                    const SizedBox(height: 12),
                    FilledButton(
                      style: FilledButton.styleFrom(backgroundColor: GlyTheme.coral),
                      onPressed: _chefBusy ? null : _runChef,
                      child: Text(_chefBusy ? 'Generating...' : 'Generate Recipe',
                          style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700)),
                    ),
                    if (_chefResult != null) ...[
                      const SizedBox(height: 14),
                      Card(
                        child: Padding(
                          padding: const EdgeInsets.all(14),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text((_chefResult!['recipe_title'] ?? '').toString(),
                                  style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w800)),
                              const SizedBox(height: 6),
                              Text((_chefResult!['suitability_verdict'] ?? '').toString(),
                                  style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13)),
                              const SizedBox(height: 10),
                              Builder(builder: (_) {
                                final n = (_chefResult!['nutrition'] as Map<String, dynamic>?) ?? {};
                                return Text(
                                  'Carbs: ${n['carbs_g']}g · Sugar: ${n['sugar_g']}g · Fibre: ${n['fibre_g']}g · Protein: ${n['protein_g']}g · ${n['calories_kcal']} kcal · GL ${n['estimated_gl']}',
                                  style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w600, color: GlyTheme.coral),
                                );
                              }),
                              const Divider(height: 18),
                              ...((_chefResult!['steps'] as List<dynamic>?) ?? []).asMap().entries.map(
                                    (e) => Padding(
                                      padding: const EdgeInsets.only(bottom: 6),
                                      child: Text('${e.key + 1}. ${e.value}', style: const TextStyle(fontSize: 13)),
                                    ),
                                  ),
                            ],
                          ),
                        ),
                      ),
                      VerificationCard(
                        verification: _chefResult!['verification'] as Map<String, dynamic>?,
                        voice: widget.voice,
                      ),
                    ],
                  ],
                ),

                // Tab 3: Log Meal
                ListView(
                  padding: const EdgeInsets.all(16),
                  children: [
                    const Text('Log a Meal', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
                    const SizedBox(height: 12),
                    TextField(
                      controller: _logDescCtrl,
                      decoration: const InputDecoration(
                        labelText: 'What did you eat? (e.g. Daal + 1 roti)',
                        border: OutlineInputBorder(),
                      ),
                    ),
                    const SizedBox(height: 10),
                    DropdownButtonFormField<String>(
                      initialValue: _logType,
                      decoration: const InputDecoration(labelText: 'Meal Slot', border: OutlineInputBorder(), isDense: true),
                      items: const [
                        DropdownMenuItem(value: 'breakfast', child: Text('Breakfast')),
                        DropdownMenuItem(value: 'lunch', child: Text('Lunch')),
                        DropdownMenuItem(value: 'dinner', child: Text('Dinner')),
                        DropdownMenuItem(value: 'snack', child: Text('Snack')),
                      ],
                      onChanged: (v) => setState(() => _logType = v ?? 'lunch'),
                    ),
                    const SizedBox(height: 10),
                    TextField(
                      controller: _logSugarCtrl,
                      keyboardType: TextInputType.number,
                      decoration: const InputDecoration(
                        labelText: 'Optional post-meal sugar (mg/dL)',
                        border: OutlineInputBorder(),
                      ),
                    ),
                    const SizedBox(height: 14),
                    FilledButton(
                      style: FilledButton.styleFrom(backgroundColor: GlyTheme.coral),
                      onPressed: _logBusy ? null : _logMeal,
                      child: Text(_logBusy ? 'Saving...' : 'Save Meal',
                          style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700)),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
