import 'package:flutter/material.dart';
import '../theme.dart';

String? resolveMealImageUrl(String baseUrl, String? rawUrl) {
  if (rawUrl == null || rawUrl.trim().isEmpty) return null;
  final u = rawUrl.trim();
  if (u.startsWith('http://') || u.startsWith('https://')) return u;
  if (u.startsWith('/')) return '$baseUrl$u';
  return '$baseUrl/$u';
}

class MealDetailScreen extends StatelessWidget {
  final String baseUrl;
  final Map<String, dynamic> recipe;

  const MealDetailScreen({super.key, required this.baseUrl, required this.recipe});

  @override
  Widget build(BuildContext context) {
    final nut = (recipe['nutrition'] as Map<String, dynamic>?) ?? {};
    final steps = (recipe['steps'] as List<dynamic>? ?? []).cast<String>();
    final ings = (recipe['ingredients'] as List<dynamic>? ?? []).cast<Map<String, dynamic>>();
    final imgUrl = resolveMealImageUrl(baseUrl, recipe['image_url']?.toString());
    final fitNote = (recipe['fit_note'] ?? '').toString();
    final guidance = (recipe['guidance_note'] ?? '').toString();

    return Scaffold(
      appBar: AppBar(title: const Text('Meal Prep & Nutrition')),
      body: SafeArea(
        top: false,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 72),
          children: [
            ClipRRect(
              borderRadius: BorderRadius.circular(20),
              child: imgUrl != null
                  ? Image.network(
                      imgUrl,
                      height: 200,
                      width: double.infinity,
                      fit: BoxFit.cover,
                      errorBuilder: (_, __, ___) => _fallbackBanner(),
                    )
                  : _fallbackBanner(),
            ),
            const SizedBox(height: 14),
            Text((recipe['name'] ?? 'Meal').toString(), style: Theme.of(context).textTheme.headlineSmall),
            if (fitNote.isNotEmpty) ...[
              const SizedBox(height: 8),
              Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: GlyTheme.emerald.withValues(alpha: 0.12),
                  borderRadius: BorderRadius.circular(14),
                ),
                child: Row(
                  children: [
                    const Icon(Icons.check_circle_outline, color: GlyTheme.emerald, size: 18),
                    const SizedBox(width: 8),
                    Expanded(child: Text(fitNote, style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w600))),
                  ],
                ),
              ),
            ],
            if (nut.isNotEmpty) ...[
              const SizedBox(height: 14),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  _macroChip('Carbs', '${nut['carbs_g'] ?? 0}g'),
                  _macroChip('Sugar', '${nut['sugar_g'] ?? 0}g'),
                  _macroChip('Protein', '${nut['protein_g'] ?? 0}g'),
                  _macroChip('Fat', '${nut['fat_g'] ?? 0}g'),
                  _macroChip('Fibre', '${nut['fibre_g'] ?? 0}g'),
                  if (nut['kcal'] != null) _macroChip('Energy', '${nut['kcal']} kcal'),
                ],
              ),
            ],
            if (guidance.isNotEmpty) ...[
              const SizedBox(height: 12),
              Text(guidance, style: Theme.of(context).textTheme.bodySmall),
            ],
            if (ings.isNotEmpty) ...[
              const SizedBox(height: 18),
              const Text('Ingredients', style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15.5)),
              const SizedBox(height: 8),
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    children: ings
                        .map((i) => Padding(
                              padding: const EdgeInsets.only(bottom: 6),
                              child: Row(
                                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                                children: [
                                  Expanded(child: Text((i['name'] ?? '').toString(), style: const TextStyle(fontSize: 13.5))),
                                  Text('${(i['grams'] as num?)?.round() ?? 0}g',
                                      style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13)),
                                ],
                              ),
                            ))
                        .toList(),
                  ),
                ),
              ),
            ],
            if (steps.isNotEmpty) ...[
              const SizedBox(height: 18),
              const Text('Preparation Steps', style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15.5)),
              const SizedBox(height: 8),
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: steps.asMap().entries.map((e) {
                      return Padding(
                        padding: const EdgeInsets.only(bottom: 10),
                        child: Row(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            CircleAvatar(
                              radius: 11,
                              backgroundColor: GlyTheme.coral.withValues(alpha: 0.15),
                              child: Text('${e.key + 1}',
                                  style: const TextStyle(fontSize: 11, fontWeight: FontWeight.w800, color: GlyTheme.coral)),
                            ),
                            const SizedBox(width: 10),
                            Expanded(child: Text(e.value, style: const TextStyle(fontSize: 13.5, height: 1.4))),
                          ],
                        ),
                      );
                    }).toList(),
                  ),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _fallbackBanner() => Container(
        height: 160,
        width: double.infinity,
        color: GlyTheme.coral.withValues(alpha: 0.12),
        child: const Icon(Icons.restaurant, color: GlyTheme.coral, size: 42),
      );

  Widget _macroChip(String label, String value) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        decoration: BoxDecoration(
          color: GlyTheme.peachTint,
          borderRadius: BorderRadius.circular(14),
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(value, style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 13.5, color: GlyTheme.lightInk)),
            Text(label, style: const TextStyle(fontSize: 11, color: GlyTheme.lightMuted)),
          ],
        ),
      );
}
