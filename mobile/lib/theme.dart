import 'package:flutter/material.dart';

class GlyTheme {
  static const Color coral = Color(0xFFEF4444);
  static const Color emerald = Color(0xFF239B62);
  static const Color amber = Color(0xFFF59E0B);
  static const Color berry = Color(0xFF8E2C5A);

  static const Color lightBg = Color(0xFFFAF9F6);
  static const Color lightCard = Color(0xFFFFFFFF);
  static const Color lightBorder = Color(0xFFE5E2DC);
  static const Color lightInk = Color(0xFF18181B);
  static const Color lightMuted = Color(0xFF64748B);

  static const Color darkBg = Color(0xFF0D1015);
  static const Color darkCard = Color(0xFF151921);
  static const Color darkBorder = Color(0xFF262C38);
  static const Color darkInk = Color(0xFFF4F4F5);
  static const Color darkMuted = Color(0xFF94A3B8);

  static ThemeData light() => ThemeData(
        useMaterial3: true,
        brightness: Brightness.light,
        scaffoldBackgroundColor: lightBg,
        colorScheme: ColorScheme.fromSeed(
          seedColor: coral,
          brightness: Brightness.light,
          primary: coral,
          surface: lightCard,
        ),
        cardTheme: CardThemeData(
          color: lightCard,
          elevation: 0,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(18),
            side: const BorderSide(color: lightBorder),
          ),
        ),
        appBarTheme: const AppBarTheme(
          backgroundColor: lightBg,
          foregroundColor: lightInk,
          elevation: 0,
          scrolledUnderElevation: 0,
        ),
      );

  static ThemeData dark() => ThemeData(
        useMaterial3: true,
        brightness: Brightness.dark,
        scaffoldBackgroundColor: darkBg,
        colorScheme: ColorScheme.fromSeed(
          seedColor: coral,
          brightness: Brightness.dark,
          primary: coral,
          surface: darkCard,
        ),
        cardTheme: CardThemeData(
          color: darkCard,
          elevation: 0,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(18),
            side: const BorderSide(color: darkBorder),
          ),
        ),
        appBarTheme: const AppBarTheme(
          backgroundColor: darkBg,
          foregroundColor: darkInk,
          elevation: 0,
          scrolledUnderElevation: 0,
        ),
      );
}
