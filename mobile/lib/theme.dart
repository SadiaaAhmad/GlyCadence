import 'package:flutter/material.dart';

class GlyTheme {
  static const Color coral = Color(0xFFFF5A36);
  static const Color emerald = Color(0xFF1F9D63);
  static const Color amber = Color(0xFFF59E0B);
  static const Color berry = Color(0xFF8E2C5A);

  // Soft minimal pastel card tints
  static const Color mintTint = Color(0xFFE9F6EE);
  static const Color peachTint = Color(0xFFFFEFE9);
  static const Color sandTint = Color(0xFFFBF4E6);
  static const Color lavenderTint = Color(0xFFF1EEFF);

  static const Color lightBg = Color(0xFFF7F6F2);
  static const Color lightCard = Color(0xFFFFFFFF);
  static const Color lightBorder = Color(0xFFEBE8E1);
  static const Color lightInk = Color(0xFF141518);
  static const Color lightMuted = Color(0xFF6B7280);

  static const Color darkBg = Color(0xFF0E1015);
  static const Color darkCard = Color(0xFF161922);
  static const Color darkBorder = Color(0xFF262B37);
  static const Color darkInk = Color(0xFFF4F4F5);
  static const Color darkMuted = Color(0xFF94A3B8);

  static InputDecorationTheme _inputTheme(Color border, Color fill) => InputDecorationTheme(
        filled: true,
        fillColor: fill,
        isDense: true,
        contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 13),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide(color: border),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide(color: border),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: coral, width: 1.5),
        ),
      );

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
        textTheme: const TextTheme(
          headlineSmall: TextStyle(fontSize: 24, fontWeight: FontWeight.w800, letterSpacing: -0.6, color: lightInk),
          titleMedium: TextStyle(fontSize: 16, fontWeight: FontWeight.w700, letterSpacing: -0.2, color: lightInk),
          bodyMedium: TextStyle(fontSize: 14, color: lightInk),
          bodySmall: TextStyle(fontSize: 12.5, color: lightMuted),
        ),
        inputDecorationTheme: _inputTheme(lightBorder, lightBg),
        filledButtonTheme: FilledButtonThemeData(
          style: FilledButton.styleFrom(
            shape: const StadiumBorder(),
            padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 13),
          ),
        ),
        outlinedButtonTheme: OutlinedButtonThemeData(
          style: OutlinedButton.styleFrom(
            shape: const StadiumBorder(),
            side: const BorderSide(color: lightBorder),
          ),
        ),
        cardTheme: CardThemeData(
          color: lightCard,
          elevation: 0,
          margin: EdgeInsets.zero,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(22),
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
        textTheme: const TextTheme(
          headlineSmall: TextStyle(fontSize: 24, fontWeight: FontWeight.w800, letterSpacing: -0.6, color: darkInk),
          titleMedium: TextStyle(fontSize: 16, fontWeight: FontWeight.w700, letterSpacing: -0.2, color: darkInk),
          bodyMedium: TextStyle(fontSize: 14, color: darkInk),
          bodySmall: TextStyle(fontSize: 12.5, color: darkMuted),
        ),
        inputDecorationTheme: _inputTheme(darkBorder, darkBg),
        filledButtonTheme: FilledButtonThemeData(
          style: FilledButton.styleFrom(
            shape: const StadiumBorder(),
            padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 13),
          ),
        ),
        outlinedButtonTheme: OutlinedButtonThemeData(
          style: OutlinedButton.styleFrom(
            shape: const StadiumBorder(),
            side: const BorderSide(color: darkBorder),
          ),
        ),
        cardTheme: CardThemeData(
          color: darkCard,
          elevation: 0,
          margin: EdgeInsets.zero,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(22),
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
