import { api } from './api.js';
import { isoDate } from './ui.js';

const KEY = 'pk-alerts', SEEN = 'pk-alerts-seen';

export const alertsOn = () => localStorage.getItem(KEY) === '1' && 'Notification' in window && Notification.permission === 'granted';

export async function enableAlerts() {
  if (!('Notification' in window)) throw new Error('This browser does not support notifications.');
  const r = await Notification.requestPermission();
  if (r !== 'granted') throw new Error('Notifications are blocked. Allow them in your browser settings.');
  localStorage.setItem(KEY, '1');
  if ('serviceWorker' in navigator && window.PushManager) {
    const config = await api('/push/config');
    if (config.public_key) {
      const registration = await navigator.serviceWorker.ready;
      const existing = await registration.pushManager.getSubscription();
      const subscription = existing || await registration.pushManager.subscribe({
        userVisibleOnly: true, applicationServerKey: decodeKey(config.public_key)
      });
      await api('/push/subscriptions', { method: 'POST', body: subscription.toJSON() });
    }
  }
  await checkAlerts(true);
}

function decodeKey(value) {
  const padded = value.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - value.length % 4) % 4);
  return Uint8Array.from(atob(padded), c => c.charCodeAt(0));
}

export async function disableAlerts() {
  localStorage.removeItem(KEY);
  if (!('serviceWorker' in navigator)) return;
  const registration = await navigator.serviceWorker.ready;
  const subscription = await registration.pushManager.getSubscription();
  if (!subscription) return;
  await api('/push/subscriptions?endpoint=' + encodeURIComponent(subscription.endpoint), { method: 'DELETE' });
  await subscription.unsubscribe();
}

/** Shows one notification per day (and per change) for promises that are due today or overdue. */
export async function checkAlerts(force = false) {
  if (!alertsOn()) return;
  const rows = await api('/promises?status=open');
  const today = isoDate();
  const late = rows.filter(p => p.due && p.due < today).length;
  const now = rows.filter(p => p.due === today).length;
  const reminders = rows.filter(p => p.remind_at && new Date(p.remind_at) <= new Date());
  if (!late && !now && !reminders.length) return;
  const key = `${today}|${late}|${now}|${reminders.map(p => `${p.id}:${p.remind_at}`).join(',')}`;
  if (!force && localStorage.getItem(SEEN) === key) return;
  localStorage.setItem(SEEN, key);
  const body = `${now} due today, ${late} overdue, ${reminders.length} custom reminders`;
  try {
    const reg = navigator.serviceWorker && await navigator.serviceWorker.ready;
    if (reg) return await reg.showNotification('Promise Keeper', { body, icon: '/icon-192.png' });
  } catch { /* fall back below */ }
  new Notification('Promise Keeper', { body });
}
