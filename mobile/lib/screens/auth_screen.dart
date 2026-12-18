import 'package:flutter/material.dart';
import '../services/api_client.dart';
import '../theme.dart';

class AuthScreen extends StatefulWidget {
  final GlyApiClient api;
  final VoidCallback onAuthenticated;

  const AuthScreen({super.key, required this.api, required this.onAuthenticated});

  @override
  State<AuthScreen> createState() => _AuthScreenState();
}

class _AuthScreenState extends State<AuthScreen> {
  final _emailCtrl = TextEditingController();
  final _passCtrl = TextEditingController();
  late final TextEditingController _serverCtrl;
  bool _isRegister = false;
  bool _busy = false;
  bool _obscurePass = true;
  bool _rememberMe = true;
  bool _showServer = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _serverCtrl = TextEditingController(text: widget.api.baseUrl);
  }

  @override
  void dispose() {
    _emailCtrl.dispose();
    _passCtrl.dispose();
    _serverCtrl.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final email = _emailCtrl.text.trim();
    final pass = _passCtrl.text;
    if (email.isEmpty || !email.contains('@')) {
      setState(() => _error = 'Please enter a valid email address.');
      return;
    }
    if (pass.length < 6) {
      setState(() => _error = 'Password must be at least 6 characters.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.api.setBaseUrl(_serverCtrl.text);
      if (_isRegister) {
        await widget.api.register(email, pass);
      }
      await widget.api.login(email, pass);
      final pts = await widget.api.listPatients();
      if (pts.isNotEmpty) {
        await widget.api.setActivePatientId(pts.first['id'].toString());
      }
      widget.onAuthenticated();
    } catch (e) {
      setState(() => _error = e.toString().replaceFirst('Exception: ', ''));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _showForgotPasswordDialog() {
    showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Reset Password'),
        content: const Text(
          'Your GlyCadence account is stored locally on your backend server. '
          'If you forgot your password, you can create a new account or ask your clinic administrator to reset it.',
        ),
        actions: [
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: GlyTheme.coral),
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Got it', style: TextStyle(color: Colors.white)),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 420),
              child: Card(
                child: Padding(
                  padding: const EdgeInsets.all(24),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Image.asset('assets/images/glycadence-logo.png', height: 76),
                      const SizedBox(height: 10),
                      RichText(
                        text: TextSpan(
                          style: Theme.of(context).textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w800),
                          children: const [
                            TextSpan(text: 'Gly'),
                            TextSpan(text: 'Cadence', style: TextStyle(color: GlyTheme.coral)),
                          ],
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        _isRegister ? 'Create your personal care account' : 'Sign in to your daily companion',
                        style: Theme.of(context).textTheme.bodySmall,
                        textAlign: TextAlign.center,
                      ),
                      const SizedBox(height: 20),
                      TextField(
                        controller: _emailCtrl,
                        keyboardType: TextInputType.emailAddress,
                        textInputAction: TextInputAction.next,
                        decoration: const InputDecoration(
                          labelText: 'Email',
                          prefixIcon: Icon(Icons.email_outlined, size: 18),
                        ),
                      ),
                      const SizedBox(height: 12),
                      TextField(
                        controller: _passCtrl,
                        obscureText: _obscurePass,
                        textInputAction: TextInputAction.done,
                        onSubmitted: (_) => _submit(),
                        decoration: InputDecoration(
                          labelText: 'Password',
                          prefixIcon: const Icon(Icons.lock_outline, size: 18),
                          suffixIcon: IconButton(
                            icon: Icon(_obscurePass ? Icons.visibility_off : Icons.visibility, size: 18),
                            onPressed: () => setState(() => _obscurePass = !_obscurePass),
                          ),
                        ),
                      ),
                      const SizedBox(height: 6),
                      Row(
                        children: [
                          Checkbox(
                            value: _rememberMe,
                            activeColor: GlyTheme.coral,
                            onChanged: (v) => setState(() => _rememberMe = v ?? true),
                          ),
                          const Text('Remember me', style: TextStyle(fontSize: 12.5)),
                          const Spacer(),
                          if (!_isRegister)
                            TextButton(
                              onPressed: _showForgotPasswordDialog,
                              child: const Text('Forgot password?', style: TextStyle(fontSize: 12.5)),
                            ),
                        ],
                      ),
                      Align(
                        alignment: Alignment.centerRight,
                        child: TextButton.icon(
                          onPressed: () => setState(() => _showServer = !_showServer),
                          icon: const Icon(Icons.dns_outlined, size: 15),
                          label: Text(_showServer ? 'Hide Server URL' : 'Server URL', style: const TextStyle(fontSize: 12)),
                        ),
                      ),
                      if (_showServer) ...[
                        TextField(
                          controller: _serverCtrl,
                          decoration: const InputDecoration(
                            labelText: 'Backend API URL',
                            helperText: 'USB adb reverse: http://127.0.0.1:8010',
                          ),
                        ),
                        const SizedBox(height: 12),
                      ],
                      if (_error != null) ...[
                        Container(
                          width: double.infinity,
                          padding: const EdgeInsets.all(10),
                          decoration: BoxDecoration(
                            color: GlyTheme.coral.withValues(alpha: 0.12),
                            borderRadius: BorderRadius.circular(10),
                          ),
                          child: Text(_error!, style: const TextStyle(color: GlyTheme.coral, fontSize: 12.5)),
                        ),
                        const SizedBox(height: 12),
                      ],
                      SizedBox(
                        width: double.infinity,
                        height: 46,
                        child: FilledButton(
                          style: FilledButton.styleFrom(backgroundColor: GlyTheme.coral),
                          onPressed: _busy ? null : _submit,
                          child: _busy
                              ? const SizedBox(
                                  height: 18,
                                  width: 18,
                                  child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                                )
                              : Text(
                                  _isRegister ? 'Create Account' : 'Sign In',
                                  style: const TextStyle(fontWeight: FontWeight.w700, color: Colors.white),
                                ),
                        ),
                      ),
                      const SizedBox(height: 8),
                      TextButton(
                        onPressed: () => setState(() {
                          _isRegister = !_isRegister;
                          _error = null;
                        }),
                        child: Text(_isRegister ? 'Already have an account? Sign In' : 'New here? Create Account'),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
