import { useEffect, useState } from 'react';
import { telegramRequest } from './lib/telegramApi.js';

export default function TelegramConnection({ onConnectedChange }) {
  const [step, setStep] = useState('loading');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let active = true;
    telegramRequest('connection').then(result => {
      if (!active) return;
      setStep(result.connected ? 'connected' : 'phone');
      onConnectedChange(result.connected);
    }).catch(error => { if (active) { setError(error.message); setStep('unavailable'); onConnectedChange(false); } });
    return () => { active = false; };
  }, [refresh, onConnectedChange]);

  const submit = async event => {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const values = new FormData(form);
    setBusy(true); setError(''); setNotice('');
    try {
      const payload = step === 'phone' ? { phone: values.get('phone').trim() }
        : step === 'code' ? { code: values.get('code').trim() } : { password: values.get('password') };
      const result = await telegramRequest(step === 'phone' ? 'code' : 'verify', { method: 'POST', body: JSON.stringify(payload) });
      form.reset();
      setStep(result.step);
      onConnectedChange(result.step === 'connected');
    } catch (error) { setError(error.message); }
    finally { setBusy(false); }
  };
  const disconnect = async () => {
    if (busy) return;
    setBusy(true); setError('');
    try {
      const result = await telegramRequest('connection', { method: 'DELETE' });
      setStep('phone'); onConnectedChange(false);
      setNotice(result.revoked ? 'Telegram disconnected. Saved messages remain in your maps.'
        : 'Connection deleted from GeoMapper. Telegram could not confirm revocation; end the GeoMapper session in Telegram Settings → Devices.');
    } catch (error) { setError(error.message); }
    finally { setBusy(false); }
  };
  return <section className="telegram-connection" aria-label="Telegram account">
    <h3>Your Telegram account</h3>
    {step === 'loading' && <p role="status">Checking connection…</p>}
    {step === 'connected' ? <><p>Telegram connected. Imports use your account.</p><button className="reset-button" disabled={busy} onClick={disconnect}>{busy ? 'Disconnecting…' : 'Disconnect Telegram'}</button></>
      : ['phone', 'code', 'password'].includes(step) && <form onSubmit={submit}>
        {step === 'phone' && <><p>Connect Telegram to import channels you can access. GeoMapper stores an encrypted session so it can read your chosen channels.</p><label>Phone number<input name="phone" type="tel" autoComplete="tel" placeholder="+12025550123" pattern="\+[1-9][0-9]{6,14}" maxLength={16} required disabled={busy} /></label></>}
        {step === 'code' && <><p>Enter the login code sent by Telegram. Check your Telegram app first.</p><label>Telegram code<input name="code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{4,8}" maxLength={8} required disabled={busy} /></label></>}
        {step === 'password' && <label>Telegram two-step verification password<input name="password" type="password" autoComplete="current-password" maxLength={256} required disabled={busy} /></label>}
        <button className="button small" disabled={busy}>{busy ? 'Please wait…' : step === 'phone' ? 'Connect Telegram' : 'Verify'}</button>
        {['code', 'password'].includes(step) && <button className="reset-button" type="button" disabled={busy} onClick={() => { setStep('phone'); setError(''); }}>Start again</button>}
      </form>}
    {step === 'unavailable' && <button className="reset-button" onClick={() => { setError(''); setRefresh(value => value + 1); }}>Retry connection check</button>}
    {error && <p role="alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
  </section>;
}
