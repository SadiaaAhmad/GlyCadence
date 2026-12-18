import 'package:flutter/material.dart';
import '../services/api_client.dart';
import '../services/voice_service.dart';
import '../theme.dart';
import '../widgets/ui_states.dart';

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
  String? _planError;
  bool _chefBusy = false;
  bool _logBusy = false;

  final _searchCtrl = TextEditingController();
  String _searchQuery = '';
  String _slotFilter = 'all';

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
    _searchCtrl.dispose();
    _ingCtrl.dispose();
    _logDescCtrl.dispose();
    _logSugarCtrl.dispose();
    super.dispose();
  }

  Future<void> _loadPlan() async {
    setState(() {
      _loadingPlan = true;
      _planError = null;
    });
    try {
      final p = await widget.api.getMealPlan(widget.patientId);
      if (mounted) setState(() => _plan = p);
    } catch (_) {
      if (mounted) setState(() => _planError = 'Could not load your meal plan.');
    } finally {
      if (mounted) setState(() => _loadingPlan = false);
    }
  }

  Future<void> _runChef() async {
    if (_ingCtrl.text.trim().isEmpty) {
      showGlyToast(context, 'Enter at least one ingredient.', isError: true);
      return;
    }
    setState(() => _chefBusy = true);
    try {
      final r = await widget.api.makeRecipeFromIngredients(widget.patientId, _ingCtrl.text.trim(), _chefType);
      if (mounted) setState(() => _chefResult = r);
    } catch (_) {
      if (mounted) showGlyToast(context, 'Could not generate recipe. Try again.', isError: true);
    } finally {
      if (mounted) setState(() => _chefBusy = false);
    }
  }

  Future<void> _logMeal() async {
    if (_logDescCtrl.text.trim().isEmpty) {
      showGlyToast(context, 'Describe what you ate.', isError: true);
      return;
    }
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
      if (mounted) showGlyToast(context, 'Meal logged to your history.', isSuccess: true);
    } catch (_) {
      if (mounted) showGlyToast(context, 'Could not save meal.', isError: true);
    } finally {
      if (mounted) setState(() => _logBusy = false);
    }
  }

  Widget _mealThumb(String? url) {
    return ClipRRect(
      borderRadius: BorderRadius.circular(10),
      child: (url != null && url.isNotEmpty)
          ? Image.network(
              url,
              width: 56,
              height: 56,
              fit: BoxFit.cover,
              errorBuilder: (_, __, ___) => Container(
                width: 56,
                height: 56,
                color: GlyTheme.coral.withValues(alpha: 0.12),
                child: const Icon(Icons.restaurant, color: GlyTheme.coral, size: 22),
              ),
            )
          : Container(
              width: 56,
              height: 56,
              color: GlyTheme.coral.withValues(alpha: 0.12),
              child: const Icon(Icons.restaurant, color: GlyTheme.coral, size: 22),
            ),
    );
  }

  void _showRecipeSheet(Map<String, dynamic> rec) {
    final nut = (rec['nutrition'] as Map<String, dynamic>?) ?? {};
    final steps = (rec['steps'] as List<dynamic>? ?? []).cast<String>();
    final img = rec['image_url']?.toString();
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(22))),
      builder: (ctx) => Padding(
        padding: const EdgeInsets.fromLTRB(20, 14, 20, 28),
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (img != null && img.isNotEmpty) ...[
                ClipRRect(
                  borderRadius: BorderRadius.circular(14),
                  child: Image.network(
                    img,
                    height: 170,
                    width: double.infinity,
                    fit: BoxFit.cover,
                    errorBuilder: (_, __, ___) => const SizedBox.shrink(),
                  ),
                ),
                const SizedBox(height: 12),
              ],
              Text((rec['name'] ?? '').toString(), style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
              const SizedBox(height: 4),
              Text(
                '${nut['carbs_g']}g carbs · ${nut['sugar_g']}g sugar · ${nut['fibre_g']}g fibre · ${nut['protein_g']}g protein · ${nut['kcal']} kcal',
                style: const TextStyle(fontSize: 12.5, color: GlyTheme.coral, fontWeight: FontWeight.w600),
              ),
              if ((rec['guidance_note'] ?? '').toString().isNotEmpty) ...[
                const SizedBox(height: 8),
                Text((rec['guidance_note'] ?? '').toString(), style: const TextStyle(fontSize: 13)),
              ],
              if (steps.isNotEmpty) ...[
                const Divider(height: 18),
                const Text('Quick Steps', style: TextStyle(fontWeight: FontWeight.w700, fontSize: 14)),
                const SizedBox(height: 6),
                ...steps.asMap().entries.map(
                      (e) => Padding(
                        padding: const EdgeInsets.only(bottom: 5),
                        child: Text('${e.key + 1}. ${e.value}', style: const TextStyle(fontSize: 13)),
                      ),
                    ),
              ],
            ],
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final allSlots = ((_plan?['slots'] as List<dynamic>?) ?? []).cast<Map<String, dynamic>>();
    final glucoseAnalysis = (_plan?['glucose_analysis'] ?? '').toString();
    final q = _searchQuery.trim().toLowerCase();
    final filteredSlots = allSlots.where((sl) {
      final slotName = (sl['slot'] ?? '').toString().toLowerCase();
      if (_slotFilter != 'all' && slotName != _slotFilter) return false;
      if (q.isEmpty) return true;
      final recs = (sl['recommended_recipes'] as List<dynamic>? ?? []).cast<Map<String, dynamic>>();
      return slotName.contains(q) || recs.any((r) => (r['name'] ?? '').toString().toLowerCase().contains(q));
    }).toList();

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
                // Tab 1: Personalized Meal Plan based on Glucose Track
                if (_loadingPlan)
                  const Center(child: CircularProgressIndicator(color: GlyTheme.coral))
                else if (_planError != null)
                  GlyStateView(
                    icon: Icons.restaurant_menu,
                    title: 'Meal Plan Unavailable',
                    subtitle: _planError!,
                    actionLabel: 'Retry',
                    onAction: _loadPlan,
                  )
                else
                  RefreshIndicator(
                    onRefresh: _loadPlan,
                    color: GlyTheme.coral,
                    child: ListView(
                      padding: const EdgeInsets.fromLTRB(16, 14, 16, 32),
                      children: [
                        if (glucoseAnalysis.isNotEmpty) ...[
                          Container(
                            padding: const EdgeInsets.all(12),
                            decoration: BoxDecoration(
                              color: GlyTheme.emerald.withValues(alpha: 0.12),
                              borderRadius: BorderRadius.circular(12),
                            ),
                            child: Row(
                              children: [
                                const Icon(Icons.insights, color: GlyTheme.emerald, size: 18),
                                const SizedBox(width: 8),
                                Expanded(
                                  child: Text(
                                    glucoseAnalysis,
                                    style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w600),
                                  ),
                                ),
                              ],
                            ),
                          ),
                          const SizedBox(height: 12),
                        ],
                        TextField(
                          controller: _searchCtrl,
                          onChanged: (v) => setState(() => _searchQuery = v),
                          decoration: InputDecoration(
                            hintText: 'Search meals...',
                            prefixIcon: const Icon(Icons.search, size: 20),
                            suffixIcon: _searchQuery.isNotEmpty
                                ? IconButton(
                                    icon: const Icon(Icons.clear, size: 18),
                                    onPressed: () {
                                      _searchCtrl.clear();
                                      setState(() => _searchQuery = '');
                                    },
                                  )
                                : null,
                          ),
                        ),
                        const SizedBox(height: 10),
                        SingleChildScrollView(
                          scrollDirection: Axis.horizontal,
                          child: Row(
                            children: ['all', 'breakfast', 'lunch', 'dinner', 'snack'].map((slot) {
                              final label = slot == 'all' ? 'All' : slot[0].toUpperCase() + slot.substring(1);
                              return Padding(
                                padding: const EdgeInsets.only(right: 6),
                                child: ChoiceChip(
                                  label: Text(label, style: const TextStyle(fontSize: 12)),
                                  selected: _slotFilter == slot,
                                  onSelected: (_) => setState(() => _slotFilter = slot),
                                ),
                              );
                            }).toList(),
                          ),
                        ),
                        const SizedBox(height: 12),
                        if (filteredSlots.isEmpty)
                          GlyStateView(
                            icon: Icons.search_off,
                            title: 'No Meals Found',
                            subtitle: 'Try a different keyword or reset your filter.',
                            actionLabel: 'Clear Filter',
                            onAction: () {
                              _searchCtrl.clear();
                              setState(() {
                                _searchQuery = '';
                                _slotFilter = 'all';
                              });
                            },
                          )
                        else
                          ...filteredSlots.map((sl) {
                            final recs = (sl['recommended_recipes'] as List<dynamic>? ?? [])
                                .cast<Map<String, dynamic>>()
                                .where((r) => q.isEmpty || (r['name'] ?? '').toString().toLowerCase().contains(q))
                                .toList();
                            return Padding(
                              padding: const EdgeInsets.only(bottom: 12),
                              child: Card(
                                child: Padding(
                                  padding: const EdgeInsets.all(14),
                                  child: Column(
                                    crossAxisAlignment: CrossAxisAlignment.start,
                                    children: [
                                      Row(
                                        mainAxisAlignment: MainAxisAlignment.spaceBetween,
                                        children: [
                                          Text(
                                            (sl['slot'] ?? '').toString().toUpperCase(),
                                            style: const TextStyle(fontWeight: FontWeight.w800, color: GlyTheme.coral, fontSize: 13),
                                          ),
                                          Text((sl['suggested_window'] ?? '').toString(),
                                              style: Theme.of(context).textTheme.bodySmall),
                                        ],
                                      ),
                                      const SizedBox(height: 4),
                                      Text((sl['reason_chip'] ?? '').toString(), style: const TextStyle(fontSize: 12)),
                                      const Divider(height: 16),
                                      ...recs.take(3).map((rec) {
                                        final nut = (rec['nutrition'] as Map<String, dynamic>?) ?? {};
                                        return ListTile(
                                          dense: true,
                                          contentPadding: const EdgeInsets.symmetric(vertical: 2),
                                          leading: _mealThumb(rec['image_url']?.toString()),
                                          title: Text((rec['name'] ?? '').toString(),
                                              style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13.5)),
                                          subtitle: Text(
                                            '${nut['carbs_g']}g carbs · ${nut['sugar_g']}g sugar · ${nut['fibre_g']}g fibre',
                                            style: const TextStyle(fontSize: 11.5),
                                          ),
                                          trailing: const Icon(Icons.chevron_right, size: 18),
                                          onTap: () => _showRecipeSheet(rec),
                                        );
                                      }),
                                    ],
                                  ),
                                ),
                              ),
                            );
                          }),
                      ],
                    ),
                  ),

                // Tab 2: Strict Kitchen Chef
                ListView(
                  padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
                  children: [
                    const Text('Kitchen Chef', style: TextStyle(fontSize: 17, fontWeight: FontWeight.w800)),
                    const SizedBox(height: 4),
                    Text('Uses only the ingredients you type.', style: Theme.of(context).textTheme.bodySmall),
                    const SizedBox(height: 14),
                    TextField(
                      controller: _ingCtrl,
                      decoration: const InputDecoration(labelText: 'Ingredients (e.g. eggs, spinach, tomato)'),
                    ),
                    const SizedBox(height: 10),
                    DropdownButtonFormField<String>(
                      initialValue: _chefType,
                      decoration: const InputDecoration(labelText: 'Meal Type'),
                      items: const [
                        DropdownMenuItem(value: 'breakfast', child: Text('Breakfast')),
                        DropdownMenuItem(value: 'lunch', child: Text('Lunch')),
                        DropdownMenuItem(value: 'dinner', child: Text('Dinner')),
                        DropdownMenuItem(value: 'snack', child: Text('Snack')),
                      ],
                      onChanged: (v) => setState(() => _chefType = v ?? 'dinner'),
                    ),
                    const SizedBox(height: 14),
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
                              const SizedBox(height: 8),
                              Builder(builder: (_) {
                                final n = (_chefResult!['nutrition'] as Map<String, dynamic>?) ?? {};
                                return Text(
                                  'Carbs ${n['carbs_g']}g · Sugar ${n['sugar_g']}g · Fibre ${n['fibre_g']}g · ${n['calories_kcal']} kcal',
                                  style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: GlyTheme.coral),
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
                    ],
                  ],
                ),

                // Tab 3: Log Meal
                ListView(
                  padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
                  children: [
                    const Text('Log a Meal', style: TextStyle(fontSize: 17, fontWeight: FontWeight.w800)),
                    const SizedBox(height: 4),
                    Text('Helps personalize your meal plan.', style: Theme.of(context).textTheme.bodySmall),
                    const SizedBox(height: 14),
                    TextField(
                      controller: _logDescCtrl,
                      decoration: const InputDecoration(labelText: 'What did you eat? (e.g. Daal + 1 roti)'),
                    ),
                    const SizedBox(height: 10),
                    DropdownButtonFormField<String>(
                      initialValue: _logType,
                      decoration: const InputDecoration(labelText: 'Meal Slot'),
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
                      decoration: const InputDecoration(labelText: 'Post-meal sugar (mg/dL, optional)'),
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
